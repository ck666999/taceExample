<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { AnswerAnalysis, Question, ReviewIssue, Task } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const questionId = Number(route.params.id);
const question = ref<Question | null>(null);
const loading = ref(false);
const reviewVisible = ref(false);
const reviewing = ref(false);
const reviewDecision = ref<"PASS" | "REJECT">("PASS");
const reviewReason = ref("");
const aiTask = ref<Task | null>(null);
const aiTaskId = ref<number | null>(null);
const aiTaskKind = ref<"review" | "analysis">("review");
const aiTaskLoading = ref(false);
const answerText = ref("");
const answerAnalysis = ref<AnswerAnalysis | null>(null);
const analyzingAnswer = ref(false);
let timer: ReturnType<typeof setInterval> | null = null;

const canReview = computed(() =>
  question.value ? ["PENDING", "REVIEWING"].includes(question.value.quality_status) : false,
);
const canPublish = computed(
  () => question.value?.quality_status === "PASS" && question.value.publish_status === "DRAFT",
);
const taskPending = computed(
  () => aiTask.value?.status === "PENDING" || aiTask.value?.status === "RUNNING",
);
const reviewIssues = computed<ReviewIssue[]>(() => {
  const raw = aiTask.value?.result_json?.issues;
  if (aiTaskKind.value !== "review" || !Array.isArray(raw)) return [];
  return raw.map((item) => {
    const value = item as Record<string, unknown>;
    return { category: String(value.category ?? ""), suggestion: String(value.suggestion ?? "") };
  });
});

onMounted(() => {
  void load();
});
onUnmounted(stopPolling);

async function load(): Promise<void> {
  loading.value = true;
  try {
    question.value = await api.questions.get(questionId);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "题目加载失败");
  } finally {
    loading.value = false;
  }
}

function stopPolling(): void {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
}

async function refreshAiTask(): Promise<void> {
  if (aiTaskId.value === null) return;
  aiTask.value = await api.tasks.get(aiTaskId.value);
  if (taskPending.value) return;
  stopPolling();
  if (aiTask.value.status === "SUCCESS") {
    await load();
    ElMessage.success(aiTaskKind.value === "review" ? "AI 审题完成" : "解析已生成");
  } else {
    ElMessage.error(aiTask.value.error_msg ?? "AI 任务失败");
  }
}

async function startAiTask(kind: "review" | "analysis"): Promise<void> {
  if (!question.value || taskPending.value) return;
  stopPolling();
  aiTaskKind.value = kind;
  aiTaskLoading.value = true;
  try {
    const ref =
      kind === "review"
        ? await api.questions.startAIReview(questionId)
        : await api.questions.generateAnalysis(questionId);
    aiTaskId.value = ref.task_id;
    aiTask.value = null;
    await refreshAiTask();
    if (taskPending.value) {
      timer = setInterval(() => {
        refreshAiTask().catch((error) => {
          stopPolling();
          ElMessage.error(error instanceof Error ? error.message : "任务状态查询失败");
        });
      }, 800);
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "任务创建失败");
  } finally {
    aiTaskLoading.value = false;
  }
}

async function submitReview(): Promise<void> {
  if (reviewDecision.value === "REJECT" && !reviewReason.value.trim()) {
    ElMessage.warning("驳回必须填写原因");
    return;
  }
  reviewing.value = true;
  try {
    question.value = await api.questions.review(questionId, {
      decision: reviewDecision.value,
      reason: reviewReason.value.trim() || undefined,
    });
    reviewVisible.value = false;
    ElMessage.success(reviewDecision.value === "PASS" ? "审核已通过" : "已驳回并标记低质");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "审核失败");
  } finally {
    reviewing.value = false;
  }
}

async function publish(): Promise<void> {
  if (!question.value || !canPublish.value) return;
  try {
    question.value = await api.questions.publish(question.value.id);
    ElMessage.success("已发布");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "发布失败");
  }
}

async function archive(): Promise<void> {
  if (!question.value) return;
  try {
    question.value = await api.questions.archive(question.value.id);
    ElMessage.success("已作废");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "作废失败");
  }
}

async function analyzeAnswer(): Promise<void> {
  if (!answerText.value.trim()) {
    ElMessage.warning("请输入试答内容");
    return;
  }
  analyzingAnswer.value = true;
  try {
    answerAnalysis.value = await api.questions.answerAnalysis(questionId, {
      answer: answerText.value.trim(),
    });
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "作答分析失败");
  } finally {
    analyzingAnswer.value = false;
  }
}

function difficultyText(value: number): string {
  return `${Math.round(value * 100)}%`;
}
</script>

<template>
  <div class="page">
    <el-card v-loading="loading" shadow="never">
      <template #header>
        <div class="header">
          <span class="title">题目详情 #{{ questionId }}</span>
          <div class="actions">
            <el-button @click="router.push('/questions')">返回列表</el-button>
            <el-button @click="router.push(`/questions/${questionId}/edit`)">编辑</el-button>
            <el-button
              v-if="question && question.publish_status !== 'ARCHIVED'"
              :loading="aiTaskLoading && aiTaskKind === 'review'"
              :disabled="taskPending"
              @click="startAiTask('review')"
            >
              AI 审题
            </el-button>
            <el-button
              v-if="question && !question.analysis"
              :loading="aiTaskLoading && aiTaskKind === 'analysis'"
              :disabled="taskPending"
              @click="startAiTask('analysis')"
            >
              生成解析
            </el-button>
            <el-button v-if="canReview" type="warning" @click="reviewVisible = true">人工审核</el-button>
            <el-button v-if="canPublish" type="success" @click="publish">发布</el-button>
            <el-button
              v-if="question && question.publish_status !== 'ARCHIVED'"
              type="warning"
              @click="archive"
            >
              作废
            </el-button>
          </div>
        </div>
      </template>

      <el-descriptions v-if="question" :column="2" border>
        <el-descriptions-item label="学科">{{ question.subject }}</el-descriptions-item>
        <el-descriptions-item label="年级">{{ question.grade }}</el-descriptions-item>
        <el-descriptions-item label="题型">{{ question.type }}</el-descriptions-item>
        <el-descriptions-item label="难度">{{ difficultyText(question.difficulty) }}</el-descriptions-item>
        <el-descriptions-item label="质量状态">{{ question.quality_status }}</el-descriptions-item>
        <el-descriptions-item label="发布状态">{{ question.publish_status }}</el-descriptions-item>
        <el-descriptions-item label="来源">{{ question.source }}</el-descriptions-item>
        <el-descriptions-item label="知识点">
          {{ question.kp_ids.length ? question.kp_ids.join(", ") : "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="题干" :span="2">
          <div class="pre">{{ question.stem }}</div>
        </el-descriptions-item>
        <el-descriptions-item label="答案" :span="2">
          <div class="pre">{{ question.answer }}</div>
        </el-descriptions-item>
        <el-descriptions-item label="解析" :span="2">
          <div class="pre">{{ question.analysis || "-" }}</div>
        </el-descriptions-item>
      </el-descriptions>

      <el-table v-if="question && question.options.length" :data="question.options" border class="options">
        <el-table-column prop="key" label="选项" width="90" />
        <el-table-column prop="content" label="内容" />
      </el-table>
    </el-card>

    <el-card v-if="aiTask" shadow="never">
      <template #header>
        <div class="header">
          <span class="title">{{ aiTaskKind === "review" ? "AI 审题结果" : "解析生成任务" }} #{{ aiTask.id }}</span>
          <el-tag :type="aiTask.status === 'SUCCESS' ? 'success' : aiTask.status === 'FAILED' ? 'danger' : 'warning'">
            {{ aiTask.status }}
          </el-tag>
        </div>
      </template>
      <el-alert v-if="aiTask.error_msg" :title="aiTask.error_msg" type="error" :closable="false" />
      <template v-else-if="aiTaskKind === 'review' && aiTask.status === 'SUCCESS'">
        <el-alert
          v-if="!reviewIssues.length"
          title="未发现问题，题目已进入待人工确认状态。"
          type="success"
          :closable="false"
        />
        <el-table v-else :data="reviewIssues" border>
          <el-table-column prop="category" label="问题类型" width="140" />
          <el-table-column prop="suggestion" label="修改建议" />
        </el-table>
      </template>
      <el-alert
        v-else-if="aiTask.status === 'SUCCESS'"
        title="解析已写回题目详情，默认不覆盖已有解析。"
        type="success"
        :closable="false"
      />
      <el-skeleton v-else :rows="2" animated />
    </el-card>

    <el-card v-if="question" shadow="never">
      <template #header><span class="title">试答与作答分析</span></template>
      <div class="answer-form">
        <el-input
          v-model="answerText"
          type="textarea"
          :rows="3"
          placeholder="输入一次试答，验证正误、错因与后续学习建议"
        />
        <el-button type="primary" :loading="analyzingAnswer" @click="analyzeAnswer">分析作答</el-button>
      </div>
      <div v-if="answerAnalysis" class="analysis-result">
        <el-alert
          :title="answerAnalysis.correct === true ? '回答正确' : answerAnalysis.correct === false ? '回答错误' : '主观题待人工判定'"
          :type="answerAnalysis.correct === true ? 'success' : answerAnalysis.correct === false ? 'error' : 'info'"
          :closable="false"
        />
        <el-descriptions :column="1" border class="analysis-details">
          <el-descriptions-item label="知识点">
            {{ answerAnalysis.knowledge_points.join("、") || "-" }}
          </el-descriptions-item>
          <el-descriptions-item label="错因 / 说明">{{ answerAnalysis.error_type || "-" }}</el-descriptions-item>
          <el-descriptions-item label="更优解法">
            <div class="pre">{{ answerAnalysis.better_solution || "-" }}</div>
          </el-descriptions-item>
        </el-descriptions>
        <ol class="next-steps">
          <li v-for="step in answerAnalysis.next_steps" :key="step">{{ step }}</li>
        </ol>
      </div>
    </el-card>

    <el-dialog v-model="reviewVisible" title="人工审核" width="520px" @open="reviewReason = ''">
      <el-form label-width="90px">
        <el-form-item label="审核结论" required>
          <el-radio-group v-model="reviewDecision">
            <el-radio value="PASS">通过</el-radio>
            <el-radio value="REJECT">驳回</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="审核意见" :required="reviewDecision === 'REJECT'">
          <el-input
            v-model="reviewReason"
            type="textarea"
            :rows="4"
            :placeholder="reviewDecision === 'REJECT' ? '请填写驳回原因（必填）' : '可选'"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reviewVisible = false">取消</el-button>
        <el-button type="primary" :loading="reviewing" @click="submitReview">提交审核</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.title {
  font-weight: 600;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}
.pre {
  white-space: pre-wrap;
  line-height: 1.6;
}
.options {
  margin-top: 16px;
}
.answer-form {
  display: flex;
  align-items: flex-end;
  gap: 12px;
}
.analysis-result,
.analysis-details {
  margin-top: 16px;
}
.next-steps {
  color: #606266;
  line-height: 1.8;
}
</style>
