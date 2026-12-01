<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { ExamStatus, MyExam } from "@ejqw/api-client";
import { showToast } from "vant";
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();
const items = ref<MyExam[]>([]);
const loading = ref(false);
const refreshing = ref(false);
const page = ref(1);
const pageSize = ref(10);
const total = ref(0);

const statusLabels: Record<ExamStatus, string> = {
  CREATED: "待开始",
  ONGOING: "进行中",
  FINISHED: "已结束",
  GRADED: "已出分",
};

onMounted(() => {
  void fetchExams();
});

async function fetchExams(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.exams.my({ page: page.value, page_size: pageSize.value });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    showToast(error instanceof Error ? error.message : "考试列表加载失败");
  } finally {
    loading.value = false;
    refreshing.value = false;
  }
}

function refresh(): void {
  page.value = 1;
  void fetchExams();
}

function parseServerTime(value: string): number {
  const hasZone = /(?:Z|[+-]\d{2}:\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`).getTime();
}

function formatTime(value: string | null): string {
  return value ? new Date(parseServerTime(value)).toLocaleString() : "时间待定";
}

function canEnter(exam: MyExam): boolean {
  if (exam.submitted || (exam.status !== "CREATED" && exam.status !== "ONGOING")) return false;
  const now = Date.now();
  if (exam.start_at && now < parseServerTime(exam.start_at)) return false;
  if (exam.end_at && now > parseServerTime(exam.end_at)) return false;
  return true;
}

function actionLabel(exam: MyExam): string {
  if (exam.submitted) return "已交卷";
  if (exam.status === "GRADED") return "已出分";
  if (exam.status === "FINISHED") return "已结束";
  const now = Date.now();
  if (exam.start_at && now < parseServerTime(exam.start_at)) return "未开始";
  if (exam.end_at && now > parseServerTime(exam.end_at)) return "已结束";
  return "进入作答";
}

function enter(exam: MyExam): void {
  if (!canEnter(exam)) return;
  void router.push(`/s/exams/${exam.exam_id}`);
}

function viewScore(exam: MyExam): void {
  void router.push(`/s/exams/${exam.exam_id}/score`);
}

function goHome(): void {
  void router.push("/s/home");
}
</script>

<template>
  <div class="shell">
    <van-nav-bar
      title="我的考试"
      left-text="首页"
      @click-left="goHome"
    >
      <template #right>
        <span class="nav-link" @click="router.push('/s/xoe')">小E答疑</span>
      </template>
    </van-nav-bar>
    <van-pull-refresh v-model="refreshing" @refresh="refresh">
      <van-notice-bar
        left-icon="info-o"
        text="答案会自动保存在本机，断线或刷新后可继续作答。"
        background="#ecf5ff"
        color="#409eff"
      />

      <div class="exam-list">
        <div v-if="loading && !refreshing" class="list-loading"><van-loading /></div>
        <van-cell-group v-for="exam in items" :key="exam.exam_id" inset class="exam-card">
          <van-cell :title="exam.name" title-class="exam-name">
            <template #right-icon>
              <van-tag :type="exam.status === 'GRADED' ? 'success' : exam.status === 'ONGOING' ? 'warning' : 'primary'">
                {{ statusLabels[exam.status] }}
              </van-tag>
            </template>
          </van-cell>
          <van-cell title="开始时间" :value="formatTime(exam.start_at)" />
          <van-cell title="结束时间" :value="formatTime(exam.end_at)" />
          <van-cell v-if="exam.submitted_at" title="交卷时间" :value="formatTime(exam.submitted_at)" />
          <van-cell v-if="exam.total_score !== null" title="考试成绩">
            <template #value><span class="score">{{ exam.total_score }} 分</span></template>
          </van-cell>
          <div class="card-actions">
            <span v-if="exam.submitted" class="submitted">已完成提交</span>
            <van-button
              v-if="exam.status === 'GRADED' && exam.submitted"
              size="small"
              type="danger"
              round
              @click="viewScore(exam)"
            >
              查看成绩单
            </van-button>
            <van-button
              v-else
              size="small"
              type="primary"
              round
              :disabled="!canEnter(exam)"
              @click="enter(exam)"
            >
              {{ actionLabel(exam) }}
            </van-button>
          </div>
        </van-cell-group>

        <van-empty v-if="!loading && !items.length" description="暂无考试安排" />
        <van-pagination
          v-if="total > pageSize"
          v-model="page"
          :total-items="total"
          :items-per-page="pageSize"
          :show-page-size="3"
          force-ellipses
          @change="fetchExams"
        />
      </div>
    </van-pull-refresh>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
}
.exam-list {
  padding: 12px 0 32px;
}
.list-loading {
  display: flex;
  justify-content: center;
  padding: 24px;
}
.exam-card {
  margin-bottom: 12px;
}
.exam-card :deep(.exam-name) {
  max-width: 220px;
  font-weight: 600;
}
.card-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 12px 16px;
}
.submitted {
  color: #969799;
  font-size: 12px;
}
.score {
  color: #ee0a24;
  font-size: 18px;
  font-weight: 600;
}
.nav-link {
  color: #1989fa;
  font-size: 13px;
}
</style>
