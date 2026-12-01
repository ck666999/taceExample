<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Exam, Report, ScoreRow } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const examId = Number(route.params.id);
const exam = ref<Exam | null>(null);
const report = ref<Report | null>(null);
const scores = ref<ScoreRow[]>([]);
const loading = ref(false);
const scoresLoading = ref(false);
const loadError = ref("");
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const releasing = ref(false);

const scoreStatusLabels: Record<ScoreRow["status"], string> = {
  PENDING: "待提交",
  GRADING: "阅卷中",
  REVIEWING: "待复核",
  DONE: "已完成",
};

onMounted(() => {
  void initialize();
});

async function initialize(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    exam.value = await api.exams.get(examId);
    report.value = await api.exams.report(examId);
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : "评考报告加载失败";
    ElMessage.error(loadError.value);
  } finally {
    loading.value = false;
  }
  await fetchScores();
}

async function fetchScores(): Promise<void> {
  scoresLoading.value = true;
  try {
    const data = await api.exams.scores(examId, { page: page.value, page_size: pageSize.value });
    scores.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "成绩列表加载失败");
  } finally {
    scoresLoading.value = false;
  }
}

async function exportScores(): Promise<void> {
  try {
    const { blob, filename } = await api.exams.export(examId);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
    ElMessage.success("成绩表已导出");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "导出失败");
  }
}

function percent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

async function publishScores(): Promise<void> {
  releasing.value = true;
  try {
    await api.exams.publishScores(examId);
    ElMessage.success("成绩已发布，学生可查看成绩单");
    await initialize();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "成绩发布失败");
  } finally {
    releasing.value = false;
  }
}

async function withdrawScores(): Promise<void> {
  releasing.value = true;
  try {
    await api.exams.withdrawScores(examId);
    ElMessage.success("成绩已撤回");
    await initialize();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "成绩撤回失败");
  } finally {
    releasing.value = false;
  }
}

function scoreText(value: number | null): string {
  return value === null ? "-" : String(value);
}
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <template #header>
        <div class="header">
          <div>
            <div class="title">评考报告 · {{ exam?.name ?? `考试 #${examId}` }}</div>
            <div class="meta">考试状态：{{ exam?.status ?? "-" }}</div>
          </div>
          <div>
            <el-button @click="router.push('/exams')">返回考试</el-button>
            <el-button @click="router.push(`/exams/${examId}/review`)">阅卷工作台</el-button>
            <el-button
              v-if="exam?.status === 'FINISHED'"
              type="success"
              :loading="releasing"
              @click="publishScores"
            >
              发布成绩
            </el-button>
            <el-button
              v-else-if="exam?.status === 'GRADED'"
              type="warning"
              :loading="releasing"
              @click="withdrawScores"
            >
              撤回成绩
            </el-button>
            <el-button type="primary" @click="exportScores">导出成绩</el-button>
          </div>
        </div>
      </template>

      <el-result v-if="loadError" icon="warning" title="暂时无法生成报告" :sub-title="loadError">
        <template #extra>
          <el-button type="primary" @click="initialize">重新加载</el-button>
        </template>
      </el-result>
      <template v-else-if="report">
        <el-row :gutter="16">
          <el-col :span="6">
            <div class="stat-card"><span>平均分</span><strong>{{ report.stats.avg }}</strong></div>
          </el-col>
          <el-col :span="6">
            <div class="stat-card"><span>最高分</span><strong>{{ report.stats.max }}</strong></div>
          </el-col>
          <el-col :span="6">
            <div class="stat-card"><span>最低分</span><strong>{{ report.stats.min }}</strong></div>
          </el-col>
          <el-col :span="6">
            <div class="stat-card"><span>及格率</span><strong>{{ percent(report.stats.pass_rate) }}</strong></div>
          </el-col>
        </el-row>
      </template>
      <el-skeleton v-else :rows="3" animated />
    </el-card>

    <template v-if="report">
      <el-row :gutter="16">
        <el-col :span="15">
          <el-card shadow="never">
            <template #header><span class="title">逐题得分情况</span></template>
            <el-table :data="report.questions" border>
              <el-table-column type="index" label="题序" width="80" />
              <el-table-column prop="question_id" label="题目 ID" width="120" />
              <el-table-column label="得分率" min-width="180">
                <template #default="{ row, $index }">
                  <div class="rate-cell">
                    <el-progress :percentage="Math.round(row.correct_rate * 100)" />
                    <el-link type="primary" @click="router.push(`/questions/${row.question_id}`)">
                      查看第 {{ $index + 1 }} 题
                    </el-link>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="avg_score" label="平均得分" width="120" />
            </el-table>
          </el-card>
        </el-col>
        <el-col :span="9">
          <el-card shadow="never">
            <template #header><span class="title">教学建议</span></template>
            <ol class="suggestions">
              <li v-for="suggestion in report.suggestions" :key="suggestion">{{ suggestion }}</li>
            </ol>
          </el-card>
        </el-col>
      </el-row>

      <el-row :gutter="16">
        <el-col :span="12">
          <el-card shadow="never">
            <template #header><span class="title">分数段分布</span></template>
            <el-table :data="report.score_distribution" border>
              <el-table-column prop="label" label="分数段" width="110" />
              <el-table-column label="分数区间" min-width="130">
                <template #default="{ row }">{{ row.min_score }} - {{ row.max_score }}</template>
              </el-table-column>
              <el-table-column prop="count" label="人数" width="90" />
              <el-table-column label="占比" width="100">
                <template #default="{ row }">{{ percent(row.ratio) }}</template>
              </el-table-column>
            </el-table>
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="never">
            <template #header><span class="title">知识点得分率</span></template>
            <el-table :data="report.knowledge_points" border>
              <el-table-column prop="name" label="知识点" min-width="140" />
              <el-table-column label="得分率" min-width="150">
                <template #default="{ row }">
                  <el-progress :percentage="Math.round(row.correct_rate * 100)" />
                </template>
              </el-table-column>
              <el-table-column label="平均分 / 满分" width="140">
                <template #default="{ row }">{{ row.avg_score }} / {{ row.full_score }}</template>
              </el-table-column>
            </el-table>
            <el-empty v-if="!report.knowledge_points.length" description="暂无知识点标注" />
          </el-card>
        </el-col>
      </el-row>
    </template>

    <el-card v-loading="loading || scoresLoading" shadow="never">
      <template #header>
        <div class="section-header"><span class="title">学生成绩</span><span>共 {{ total }} 人</span></div>
      </template>
      <el-table :data="scores" border>
        <el-table-column prop="student_id" label="学生 ID" width="100" />
        <el-table-column prop="name" label="姓名" min-width="120" />
        <el-table-column label="客观题" width="110">
          <template #default="{ row }">{{ scoreText(row.objective_score) }}</template>
        </el-table-column>
        <el-table-column label="主观题" width="110">
          <template #default="{ row }">{{ scoreText(row.subjective_score) }}</template>
        </el-table-column>
        <el-table-column label="总分" width="110">
          <template #default="{ row }">{{ scoreText(row.total_score) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="row.status === 'DONE' ? 'success' : row.status === 'REVIEWING' ? 'warning' : 'info'">
              {{ scoreStatusLabels[row.status as ScoreRow["status"]] }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        class="pager"
        layout="total, sizes, prev, pager, next"
        :page-sizes="[10, 20, 50]"
        :total="total"
        @current-change="fetchScores"
        @size-change="page = 1; fetchScores()"
      />
    </el-card>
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
.stat-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  padding: 18px;
  border-radius: 8px;
  color: #606266;
  background: #f5f7fa;
}
.stat-card strong {
  color: #303133;
  font-size: 28px;
}
.rate-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.suggestions {
  margin: 0;
  padding-left: 22px;
  color: #606266;
  line-height: 1.8;
}
.suggestions li + li {
  margin-top: 12px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
