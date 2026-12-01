<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Exam, GradingTask, ReviewItem } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const examId = Number(route.params.id);
const exam = ref<Exam | null>(null);
const progress = ref<GradingTask | null>(null);
const items = ref<ReviewItem[]>([]);
const current = ref<ReviewItem | null>(null);
const loading = ref(false);
const grading = ref(false);
const saving = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const draftScore = ref(0);
const reason = ref("");
const filterQuestion = ref("");
const filterStudent = ref("");
const filterConfidence = ref("");

function queueParams(): Record<string, unknown> {
  const params: Record<string, unknown> = { page: page.value, page_size: pageSize.value };
  if (filterQuestion.value.trim()) params.question_id = Number(filterQuestion.value);
  if (filterStudent.value.trim()) params.student_id = Number(filterStudent.value);
  if (filterConfidence.value.trim()) params.max_confidence = Number(filterConfidence.value);
  return params;
}

function applyFilters(): void {
  page.value = 1;
  void fetchQueue();
}

function resetFilters(): void {
  filterQuestion.value = "";
  filterStudent.value = "";
  filterConfidence.value = "";
  applyFilters();
}

const progressPercent = computed(() => {
  if (!progress.value?.total) return 0;
  return Math.min(100, Math.round((progress.value.done / progress.value.total) * 100));
});

onMounted(() => {
  void initialize();
});

async function initialize(): Promise<void> {
  loading.value = true;
  try {
    const [examData, progressData, queue] = await Promise.all([
      api.exams.get(examId),
      api.exams.gradeProgress(examId),
      api.exams.reviewQueue(examId, queueParams()),
    ]);
    exam.value = examData;
    progress.value = progressData;
    items.value = queue.items;
    total.value = queue.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "复核队列加载失败");
  } finally {
    loading.value = false;
  }
}

async function fetchQueue(): Promise<void> {
  loading.value = true;
  try {
    const [progressData, queue] = await Promise.all([
      api.exams.gradeProgress(examId),
      api.exams.reviewQueue(examId, queueParams()),
    ]);
    progress.value = progressData;
    items.value = queue.items;
    total.value = queue.total;
    if (current.value && !queue.items.some((item) => item.answer_id === current.value?.answer_id)) {
      current.value = null;
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "复核队列加载失败");
  } finally {
    loading.value = false;
  }
}

function selectReview(row: ReviewItem): void {
  current.value = row;
  draftScore.value = row.score ?? 0;
  reason.value = "";
}

async function startGrading(): Promise<void> {
  grading.value = true;
  try {
    progress.value = await api.exams.grade(examId);
    exam.value = await api.exams.get(examId);
    await fetchQueue();
    if (progress.value.failed) ElMessage.warning(`${progress.value.failed} 份答卷判分失败，请复核`);
    else ElMessage.success("阅卷完成");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "阅卷失败");
  } finally {
    grading.value = false;
  }
}

async function saveScore(): Promise<void> {
  if (!current.value) return;
  if (!reason.value.trim()) {
    ElMessage.warning("请填写改分理由");
    return;
  }
  if (draftScore.value < 0 || draftScore.value > current.value.max_score) {
    ElMessage.warning(`分数必须在 0-${current.value.max_score} 之间`);
    return;
  }
  saving.value = true;
  try {
    await api.exams.score(examId, current.value.answer_id, {
      score: draftScore.value,
      reason: reason.value.trim(),
    });
    ElMessage.success("改分已保存并记录复核日志");
    current.value = null;
    reason.value = "";
    if (items.value.length === 1 && page.value > 1) page.value -= 1;
    await fetchQueue();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "改分失败");
  } finally {
    saving.value = false;
  }
}

function confidenceText(value: number | null): string {
  return value === null ? "-" : `${Math.round(value * 100)}%`;
}
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div class="header">
          <div>
            <div class="title">阅卷工作台 · {{ exam?.name ?? `考试 #${examId}` }}</div>
            <div class="meta">只显示需要人工复核的主观题答卷</div>
          </div>
          <div>
            <el-button @click="router.push('/exams')">返回考试</el-button>
            <el-button @click="router.push(`/exams/${examId}/report`)">评考报告</el-button>
            <el-button type="primary" :loading="grading" @click="startGrading">开始 / 重新阅卷</el-button>
          </div>
        </div>
      </template>
      <el-row :gutter="20" align="middle">
        <el-col :span="12">
          <el-progress :percentage="progressPercent" :status="progress?.failed ? 'exception' : undefined" />
        </el-col>
        <el-col :span="12" class="progress-text">
          状态 {{ progress?.status ?? "PENDING" }} · 已判 {{ progress?.done ?? 0 }} /
          {{ progress?.total ?? 0 }} · 失败 {{ progress?.failed ?? 0 }} · 待复核 {{ total }}
        </el-col>
      </el-row>
    </el-card>

    <div class="workspace">
      <el-card shadow="never">
        <template #header>
          <div class="section-header">
            <span class="title">低置信复核队列</span>
            <el-button link type="primary" @click="fetchQueue">刷新</el-button>
          </div>
        </template>
        <div class="filters">
          <el-input v-model="filterQuestion" placeholder="题目 ID" clearable class="filter-item" />
          <el-input v-model="filterStudent" placeholder="学生 ID" clearable class="filter-item" />
          <el-input v-model="filterConfidence" placeholder="最大置信度 0-1" clearable class="filter-item" />
          <el-button type="primary" @click="applyFilters">筛选</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>
        <el-table
          v-loading="loading"
          :data="items"
          border
          highlight-current-row
          :current-row-key="current?.answer_id"
          row-key="answer_id"
          @current-change="selectReview"
        >
          <el-table-column prop="answer_id" label="答卷 ID" width="90" />
          <el-table-column prop="question_id" label="题目 ID" width="90" />
          <el-table-column prop="student_id" label="学生 ID" width="90" />
          <el-table-column prop="type" label="题型" width="90" />
          <el-table-column label="题干" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ row.stem || "-" }}</template>
          </el-table-column>
          <el-table-column label="学生作答" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ row.answer || "-" }}</template>
          </el-table-column>
          <el-table-column label="当前分 / 满分" width="120">
            <template #default="{ row }">{{ row.score ?? "-" }} / {{ row.max_score }}</template>
          </el-table-column>
          <el-table-column label="置信度" width="100">
            <template #default="{ row }">{{ confidenceText(row.confidence) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="100" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="selectReview(row)">复核改分</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-if="!loading && !items.length" description="暂无待复核答卷" />
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          class="pager"
          layout="total, prev, pager, next"
          :total="total"
          @current-change="fetchQueue"
        />
      </el-card>

      <el-card shadow="never" class="review-panel">
        <template #header><span class="title">人工复核</span></template>
        <el-empty v-if="!current" description="请选择一条待复核答卷" />
        <template v-else>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="答卷 ID">{{ current.answer_id }}</el-descriptions-item>
            <el-descriptions-item label="题目 ID">{{ current.question_id }}</el-descriptions-item>
            <el-descriptions-item label="学生 ID">{{ current.student_id }}</el-descriptions-item>
            <el-descriptions-item label="题型">{{ current.type || "-" }}</el-descriptions-item>
            <el-descriptions-item label="题干">{{ current.stem || "-" }}</el-descriptions-item>
            <el-descriptions-item label="学生作答">{{ current.answer || "-" }}</el-descriptions-item>
            <el-descriptions-item label="AI 置信度">{{ confidenceText(current.confidence) }}</el-descriptions-item>
          </el-descriptions>

          <div class="rubric-title">评分点</div>
          <el-table :data="current.rubric" border size="small">
            <el-table-column prop="item" label="得分点" min-width="100" />
            <el-table-column label="得分 / 满分" width="110">
              <template #default="{ row }">{{ row.score }} / {{ row.max }}</template>
            </el-table-column>
            <el-table-column prop="reason" label="评分依据" min-width="160" show-overflow-tooltip />
          </el-table>

          <el-form label-position="top" class="score-form">
            <el-form-item :label="`人工得分（0-${current.max_score}）`" required>
              <el-input-number
                v-model="draftScore"
                :min="0"
                :max="current.max_score"
                :step="0.5"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="改分理由（将写入复核日志）" required>
              <el-input v-model="reason" type="textarea" :rows="4" placeholder="请说明改分依据" />
            </el-form-item>
            <el-button type="primary" :loading="saving" @click="saveScore">确认改分</el-button>
          </el-form>
        </template>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.header,
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-weight: 600;
}
.meta {
  margin-top: 6px;
  color: #909399;
  font-size: 12px;
}
.progress-text {
  color: #606266;
  text-align: right;
}
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(360px, 0.9fr);
  gap: 16px;
  align-items: start;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.filter-item {
  width: 160px;
}
.rubric-title {
  margin: 16px 0 8px;
  font-weight: 600;
}
.score-form {
  margin-top: 16px;
}
@media (max-width: 1200px) {
  .workspace {
    grid-template-columns: 1fr;
  }
}
</style>
