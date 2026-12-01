<script setup lang="ts">
import { ApiError, api } from "@ejqw/api-client";
import type { AnswerItem, Exam, ExamPaper, ExamQuestion, QuestionType } from "@ejqw/api-client";
import { showConfirmDialog, showDialog, showToast } from "vant";
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

interface ExamDraft {
  answers: Record<string, string>;
  durations: Record<string, number>;
  changeCounts: Record<string, number>;
  currentIndex: number;
  startedAt: number;
  submitKey: string;
  pendingPayload: AnswerItem[] | null;
}

const route = useRoute();
const router = useRouter();
const examId = Number(route.params.id);
const draftKey = `ejqw_exam_draft_${examId}`;
const exam = ref<Exam | null>(null);
const paper = ref<ExamPaper | null>(null);
const loading = ref(true);
const loadError = ref("");
const restored = ref(false);
const submitted = ref(false);
const submitting = ref(false);
const submitError = ref("");
const online = ref(navigator.onLine);
const currentIndex = ref(0);
const answers = ref<Record<number, string>>({});
const durations = ref<Record<number, number>>({});
const changeCounts = ref<Record<number, number>>({});
const pendingPayload = ref<AnswerItem[] | null>(null);
const remainingSeconds = ref(0);
const startedAt = ref(Date.now());
const submitKey = ref<string>(crypto.randomUUID());
let deadlineAt: number | null = null;
let enteredAt = Date.now();
let timer: ReturnType<typeof setInterval> | null = null;

const typeLabels: Record<QuestionType, string> = {
  SINGLE: "单选题",
  MULTI: "多选题",
  JUDGE: "判断题",
  FILL: "填空题",
  SHORT: "简答题",
  CALC: "计算题",
};
const currentQuestion = computed<ExamQuestion | null>(
  () => paper.value?.questions[currentIndex.value] ?? null,
);
const answeredCount = computed(
  () => Object.values(answers.value).filter((answer) => answer.trim()).length,
);
const unansweredCount = computed(() => (paper.value?.questions.length ?? 0) - answeredCount.value);
const formLocked = computed(() => submitted.value || pendingPayload.value !== null);
const remainingText = computed(() => {
  if (deadlineAt === null) return "不限时";
  const hours = Math.floor(remainingSeconds.value / 3600);
  const minutes = Math.floor((remainingSeconds.value % 3600) / 60);
  const seconds = remainingSeconds.value % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(seconds).padStart(2, "0");
  return hours ? `${String(hours).padStart(2, "0")}:${mm}:${ss}` : `${mm}:${ss}`;
});
const multiAnswer = computed<string[]>({
  get: () => {
    const answer = currentQuestion.value ? answers.value[currentQuestion.value.question_id] : "";
    return answer ? answer.split(",").filter(Boolean) : [];
  },
  set: (value: string[]) => setAnswer([...value].sort().join(",")),
});

onMounted(() => {
  restoreDraft();
  window.addEventListener("online", onOnline);
  window.addEventListener("offline", onOffline);
  window.addEventListener("beforeunload", persistOnLeave);
  void initialize();
});

onUnmounted(() => {
  stopTimer();
  window.removeEventListener("online", onOnline);
  window.removeEventListener("offline", onOffline);
  window.removeEventListener("beforeunload", persistOnLeave);
  persistOnLeave();
});

function onOnline(): void {
  online.value = true;
}

function onOffline(): void {
  online.value = false;
}

function parseServerTime(value: string): number {
  const hasZone = /(?:Z|[+-]\d{2}:\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`).getTime();
}

function readNumberMap(value: unknown): Record<number, number> {
  if (!value || typeof value !== "object") return {};
  return Object.fromEntries(
    Object.entries(value)
      .map(([key, item]) => [Number(key), Number(item)])
      .filter(([key, item]) => Number.isInteger(key) && Number.isFinite(item)),
  );
}

function restoreDraft(): void {
  try {
    const raw = localStorage.getItem(draftKey);
    if (!raw) return;
    const data = JSON.parse(raw) as Partial<ExamDraft>;
    if (data.answers && typeof data.answers === "object") {
      answers.value = Object.fromEntries(
        Object.entries(data.answers).filter(([, value]) => typeof value === "string"),
      ) as unknown as Record<number, string>;
    }
    durations.value = readNumberMap(data.durations);
    changeCounts.value = readNumberMap(data.changeCounts);
    currentIndex.value = Number.isInteger(data.currentIndex) ? Number(data.currentIndex) : 0;
    startedAt.value = Number.isFinite(data.startedAt) ? Number(data.startedAt) : Date.now();
    if (typeof data.submitKey === "string" && data.submitKey) submitKey.value = data.submitKey;
    if (Array.isArray(data.pendingPayload)) pendingPayload.value = data.pendingPayload;
    restored.value = true;
    if (pendingPayload.value) submitError.value = "上次提交结果未确认，请使用相同答卷重试。";
  } catch {
    localStorage.removeItem(draftKey);
  }
}

function saveDraft(): void {
  if (!paper.value || submitted.value) return;
  const draft: ExamDraft = {
    answers: Object.fromEntries(Object.entries(answers.value)),
    durations: Object.fromEntries(Object.entries(durations.value)),
    changeCounts: Object.fromEntries(Object.entries(changeCounts.value)),
    currentIndex: currentIndex.value,
    startedAt: startedAt.value,
    submitKey: submitKey.value,
    pendingPayload: pendingPayload.value,
  };
  localStorage.setItem(draftKey, JSON.stringify(draft));
}

function persistOnLeave(): void {
  if (paper.value && !submitted.value && pendingPayload.value === null) {
    flushDuration();
    enteredAt = Date.now();
  }
  saveDraft();
}

async function initialize(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const [examData, paperData] = await Promise.all([
      api.exams.get(examId),
      api.exams.paper(examId),
    ]);
    exam.value = examData;
    paper.value = {
      ...paperData,
      questions: [...paperData.questions].sort((a, b) => a.sort_no - b.sort_no),
    };
    currentIndex.value = Math.min(Math.max(currentIndex.value, 0), paperData.questions.length - 1);
    if (currentIndex.value < 0) currentIndex.value = 0;
    deadlineAt = examData.end_at
      ? parseServerTime(examData.end_at)
      : paperData.duration_minutes > 0
        ? startedAt.value + paperData.duration_minutes * 60_000
        : null;
    enteredAt = Date.now();
    tick();
    if (deadlineAt !== null) timer = setInterval(tick, 1000);
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : "试卷加载失败";
    showToast(loadError.value);
  } finally {
    loading.value = false;
  }
}

function tick(): void {
  if (deadlineAt === null) return;
  remainingSeconds.value = Math.max(0, Math.ceil((deadlineAt - Date.now()) / 1000));
  if (remainingSeconds.value === 0) {
    stopTimer();
    if (!submitted.value && !submitting.value) void submitExam(true);
  }
}

function stopTimer(): void {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
}

function setAnswer(value: string): void {
  const question = currentQuestion.value;
  if (!question || formLocked.value) return;
  const questionId = question.question_id;
  if ((answers.value[questionId] ?? "") === value) return;
  answers.value[questionId] = value;
  changeCounts.value[questionId] = (changeCounts.value[questionId] ?? 0) + 1;
  saveDraft();
}

function isAnswered(questionId: number): boolean {
  return Boolean(answers.value[questionId]?.trim());
}

function goTo(index: number): void {
  if (!paper.value || index < 0 || index >= paper.value.questions.length) return;
  if (pendingPayload.value === null) flushDuration();
  currentIndex.value = index;
  enteredAt = Date.now();
  saveDraft();
}

function flushDuration(): void {
  const question = currentQuestion.value;
  if (!question) return;
  const questionId = question.question_id;
  durations.value[questionId] =
    (durations.value[questionId] ?? 0) + Math.max(0, Date.now() - enteredAt);
}

function buildPayload(): AnswerItem[] {
  return (paper.value?.questions ?? []).map((question) => ({
    question_id: question.question_id,
    answer: answers.value[question.question_id] ?? "",
    duration_ms: Math.round(durations.value[question.question_id] ?? 0),
    change_cnt: changeCounts.value[question.question_id] ?? 0,
  }));
}

async function submitExam(auto = false): Promise<void> {
  if (!paper.value || submitted.value || submitting.value) return;
  if (pendingPayload.value === null) {
    if (!auto) {
      try {
        await showConfirmDialog({
          title: "确认交卷",
          message: unansweredCount.value
            ? `还有 ${unansweredCount.value} 题未作答，交卷后不能修改。`
            : "交卷后不能修改，确认提交吗？",
          confirmButtonText: "确认交卷",
        });
      } catch {
        return;
      }
    }
    flushDuration();
    pendingPayload.value = buildPayload();
    saveDraft();
  }

  submitting.value = true;
  submitError.value = "";
  try {
    const result = await api.exams.submit(examId, pendingPayload.value, submitKey.value);
    submitted.value = true;
    stopTimer();
    localStorage.removeItem(draftKey);
    await showDialog({
      title: "交卷成功",
      message: `已提交 ${result.count} 道题目的答卷。`,
      confirmButtonText: "返回我的考试",
    });
    await router.replace("/s/exams");
  } catch (error) {
    if (error instanceof ApiError) {
      pendingPayload.value = null;
      submitKey.value = crypto.randomUUID();
      saveDraft();
      submitError.value = error.message;
    } else {
      submitError.value = "网络异常，提交结果尚未确认。恢复网络后请点击重试，系统会沿用同一提交标识。";
    }
    showToast(submitError.value);
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="shell">
    <van-nav-bar
      :title="paper?.name ?? '在线考试'"
      left-arrow
      @click-left="router.back()"
    >
      <template #right>
        <span :class="['countdown', { urgent: remainingSeconds > 0 && remainingSeconds <= 300 }]">
          {{ remainingText }}
        </span>
      </template>
    </van-nav-bar>

    <van-notice-bar v-if="!online" text="当前网络已断开，答案仍会保存在本机。" background="#fef0f0" color="#ee0a24" />
    <van-notice-bar v-else-if="restored" text="已恢复上次保存在本机的作答内容。" background="#f0f9eb" color="#67c23a" />
    <van-notice-bar v-if="submitError" :text="submitError" background="#fef0f0" color="#ee0a24" />

    <div v-if="loading" class="loading"><van-loading size="28px">正在取卷...</van-loading></div>
    <van-empty v-else-if="loadError" :description="loadError">
      <van-button round type="primary" @click="router.replace('/s/exams')">返回我的考试</van-button>
    </van-empty>

    <template v-else-if="paper && currentQuestion">
      <van-cell-group inset class="summary">
        <van-cell title="作答进度" :value="`${answeredCount} / ${paper.questions.length}`" />
        <van-progress :percentage="paper.questions.length ? Math.round((answeredCount / paper.questions.length) * 100) : 0" stroke-width="6" />
      </van-cell-group>

      <van-cell-group inset class="question-card">
        <div class="question-header">
          <span class="question-number">{{ currentIndex + 1 }}</span>
          <van-tag type="primary">{{ typeLabels[currentQuestion.type] }}</van-tag>
          <span class="question-score">{{ currentQuestion.score }} 分</span>
        </div>
        <div class="stem">{{ currentQuestion.stem }}</div>

        <div class="answer-area">
          <van-radio-group
            v-if="currentQuestion.type === 'SINGLE'"
            :model-value="answers[currentQuestion.question_id] ?? ''"
            :disabled="formLocked"
            @update:model-value="setAnswer(String($event))"
          >
            <van-radio
              v-for="option in currentQuestion.options"
              :key="option.key"
              :name="option.key"
              class="choice"
            >
              {{ option.key }}. {{ option.content }}
            </van-radio>
          </van-radio-group>

          <van-checkbox-group
            v-else-if="currentQuestion.type === 'MULTI'"
            v-model="multiAnswer"
            :disabled="formLocked"
          >
            <van-checkbox
              v-for="option in currentQuestion.options"
              :key="option.key"
              :name="option.key"
              shape="square"
              class="choice"
            >
              {{ option.key }}. {{ option.content }}
            </van-checkbox>
          </van-checkbox-group>

          <van-radio-group
            v-else-if="currentQuestion.type === 'JUDGE'"
            :model-value="answers[currentQuestion.question_id] ?? ''"
            :disabled="formLocked"
            @update:model-value="setAnswer(String($event))"
          >
            <van-radio name="T" class="choice">正确</van-radio>
            <van-radio name="F" class="choice">错误</van-radio>
          </van-radio-group>

          <van-field
            v-else-if="currentQuestion.type === 'FILL'"
            :model-value="answers[currentQuestion.question_id] ?? ''"
            :disabled="formLocked"
            placeholder="请输入答案"
            @update:model-value="setAnswer($event)"
          />

          <van-field
            v-else
            :model-value="answers[currentQuestion.question_id] ?? ''"
            :disabled="formLocked"
            type="textarea"
            rows="6"
            autosize
            maxlength="5000"
            show-word-limit
            placeholder="请在此输入作答内容"
            @update:model-value="setAnswer($event)"
          />
        </div>
      </van-cell-group>

      <div class="navigation">
        <van-button :disabled="currentIndex === 0" @click="goTo(currentIndex - 1)">上一题</van-button>
        <van-button
          v-if="currentIndex < paper.questions.length - 1"
          type="primary"
          @click="goTo(currentIndex + 1)"
        >
          下一题
        </van-button>
      </div>

      <van-cell-group inset title="答题卡" class="answer-sheet">
        <div class="answer-grid">
          <button
            v-for="(question, index) in paper.questions"
            :key="question.question_id"
            type="button"
            :class="['answer-number', { answered: isAnswered(question.question_id), active: index === currentIndex }]"
            @click="goTo(index)"
          >
            {{ index + 1 }}
          </button>
        </div>
        <div class="legend"><span><i class="dot answered" />已答</span><span><i class="dot" />未答</span></div>
      </van-cell-group>

      <div class="submit-bar">
        <div>
          <strong>{{ answeredCount }}/{{ paper.questions.length }}</strong> 题已答
          <div v-if="unansweredCount" class="unanswered">{{ unansweredCount }} 题未答</div>
          <div v-else class="complete">全部题目已作答</div>
        </div>
        <van-button type="danger" round :loading="submitting" :disabled="submitted" @click="submitExam(false)">
          {{ pendingPayload ? "重试提交" : "交卷" }}
        </van-button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  padding-bottom: 92px;
}
.countdown {
  color: #1989fa;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.countdown.urgent {
  color: #ee0a24;
}
.loading {
  display: flex;
  justify-content: center;
  padding-top: 120px;
}
.summary,
.question-card,
.answer-sheet {
  margin-top: 12px;
}
.summary :deep(.van-progress) {
  margin: 0 16px 16px;
}
.question-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px 16px 0;
}
.question-number {
  font-size: 22px;
  font-weight: 600;
}
.question-score {
  margin-left: auto;
  color: #ee0a24;
}
.stem {
  padding: 16px;
  color: #323233;
  font-size: 16px;
  line-height: 1.8;
  white-space: pre-wrap;
}
.answer-area {
  padding: 0 16px 16px;
}
.choice {
  padding: 10px 0;
  line-height: 1.6;
}
.navigation {
  display: flex;
  justify-content: space-between;
  padding: 16px;
}
.answer-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  padding: 16px;
}
.answer-number {
  height: 40px;
  border: 1px solid #dcdee0;
  border-radius: 6px;
  color: #646566;
  background: #fff;
  font-size: 15px;
}
.answer-number.answered {
  border-color: #1989fa;
  color: #fff;
  background: #1989fa;
}
.answer-number.active {
  outline: 2px solid #ee0a24;
  outline-offset: 2px;
}
.legend {
  display: flex;
  gap: 20px;
  padding: 0 16px 16px;
  color: #969799;
  font-size: 12px;
}
.legend span {
  display: flex;
  align-items: center;
  gap: 6px;
}
.dot {
  width: 10px;
  height: 10px;
  border: 1px solid #dcdee0;
  border-radius: 2px;
}
.dot.answered {
  border-color: #1989fa;
  background: #1989fa;
}
.submit-bar {
  position: fixed;
  z-index: 10;
  right: 0;
  bottom: 0;
  left: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px calc(12px + env(safe-area-inset-bottom));
  border-top: 1px solid #ebedf0;
  background: #fff;
}
.unanswered,
.complete {
  margin-top: 4px;
  font-size: 12px;
}
.unanswered {
  color: #ee0a24;
}
.complete {
  color: #67c23a;
}
</style>
