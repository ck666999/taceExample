<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Exam } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

const router = useRouter();
const auth = useAuthStore();
const loading = ref(false);
const exams = ref<Exam[]>([]);
const stats = reactive({ questions: 0, papers: 0, exams: 0, failed: 0 });

const examStatusLabels: Record<string, string> = {
  CREATED: "未开始",
  ONGOING: "进行中",
  FINISHED: "已结束",
  GRADED: "已出分",
};

const quickActions = [
  { label: "新建题目", desc: "手动录入单题", path: "/questions/new" },
  { label: "AI 出题", desc: "按知识点生成", path: "/questions/generate" },
  { label: "批量导入", desc: "Excel 导入题库", path: "/questions/import" },
  { label: "组卷", desc: "规则或手动组卷", path: "/papers" },
  { label: "创建考试", desc: "安排考试与名单", path: "/exams" },
  { label: "智教小E", desc: "教学问答与反馈", path: "/xoe" },
];

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const [questionStats, papers, examPage, failedTasks] = await Promise.all([
      api.questions.stats(),
      api.papers.list({ page: 1, page_size: 1 }),
      api.exams.list({ page: 1, page_size: 5 }),
      api.tasks.list({ page: 1, page_size: 1, status: "FAILED" }),
    ]);
    stats.questions = questionStats.total;
    stats.papers = papers.total;
    stats.exams = examPage.total;
    stats.failed = failedTasks.total;
    exams.value = examPage.list;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "工作台数据加载失败");
  } finally {
    loading.value = false;
  }
}

function formatTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "-";
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 6) return "夜深了";
  if (hour < 12) return "上午好";
  if (hour < 18) return "下午好";
  return "晚上好";
}
</script>

<template>
  <div class="dashboard" v-loading="loading">
    <el-card shadow="never" class="hero">
      <div>
        <div class="hello">{{ greeting() }}，{{ auth.user?.name || "老师" }}</div>
        <div class="sub">今天也一起把教学做得更轻松一点。</div>
      </div>
      <div class="hero-actions">
        <el-button type="primary" @click="router.push('/questions/new')">新建题目</el-button>
        <el-button @click="router.push('/exams')">创建考试</el-button>
      </div>
    </el-card>

    <el-alert
      v-if="stats.failed > 0"
      class="alert"
      type="warning"
      :closable="false"
      show-icon
      :title="`有 ${stats.failed} 个异步任务执行失败，请前往任务中心重试`"
    >
      <template #default>
        <el-button link type="primary" @click="router.push('/tasks')">去处理</el-button>
      </template>
    </el-alert>

    <el-row :gutter="16" class="stats">
      <el-col :xs="12" :md="6">
        <el-card shadow="hover" class="stat" @click="router.push('/questions')">
          <div class="stat-label">题目总数</div>
          <div class="stat-value">{{ stats.questions }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :md="6">
        <el-card shadow="hover" class="stat" @click="router.push('/papers')">
          <div class="stat-label">试卷数</div>
          <div class="stat-value">{{ stats.papers }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :md="6">
        <el-card shadow="hover" class="stat" @click="router.push('/exams')">
          <div class="stat-label">考试数</div>
          <div class="stat-value">{{ stats.exams }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :md="6">
        <el-card shadow="hover" class="stat" @click="router.push('/tasks')">
          <div class="stat-label">失败任务</div>
          <div class="stat-value" :class="{ danger: stats.failed > 0 }">{{ stats.failed }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :md="14">
        <el-card shadow="never" class="panel">
          <template #header>
            <div class="panel-header">
              <span>快捷入口</span>
            </div>
          </template>
          <div class="actions">
            <div v-for="action in quickActions" :key="action.path" class="action" @click="router.push(action.path)">
              <div class="action-label">{{ action.label }}</div>
              <div class="action-desc">{{ action.desc }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :md="10">
        <el-card shadow="never" class="panel">
          <template #header>
            <div class="panel-header">
              <span>最近考试</span>
              <el-button link type="primary" @click="router.push('/exams')">全部</el-button>
            </div>
          </template>
          <div v-if="!exams.length" class="empty">暂无考试，先创建一场吧</div>
          <div v-for="exam in exams" :key="exam.id" class="exam-row">
            <div class="exam-main">
              <div class="exam-name">{{ exam.name }}</div>
              <div class="exam-time">{{ formatTime(exam.start_at) }} ~ {{ formatTime(exam.end_at) }}</div>
            </div>
            <el-tag size="small" :type="exam.status === 'GRADED' ? 'success' : exam.status === 'ONGOING' ? 'warning' : 'info'">
              {{ examStatusLabels[exam.status] ?? exam.status }}
            </el-tag>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.hello {
  font-size: 20px;
  font-weight: 700;
  color: #111827;
}
.sub {
  margin-top: 6px;
  color: #909399;
  font-size: 13px;
}
.hero-actions {
  display: flex;
  gap: 8px;
}
.stats :deep(.el-col) {
  margin-bottom: 0;
}
.stat {
  cursor: pointer;
}
.stat-label {
  color: #909399;
  font-size: 13px;
}
.stat-value {
  margin-top: 8px;
  font-size: 28px;
  font-weight: 700;
  color: #303133;
}
.stat-value.danger {
  color: #f56c6c;
}
.actions {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 12px;
}
.action {
  padding: 16px;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.2s;
}
.action:hover {
  border-color: #409eff;
}
.action-label {
  font-weight: 600;
  color: #303133;
}
.action-desc {
  margin-top: 6px;
  color: #909399;
  font-size: 12px;
}
.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.exam-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px dashed #ebeef5;
}
.exam-row:last-child {
  border-bottom: none;
}
.exam-name {
  font-weight: 600;
  color: #303133;
}
.exam-time {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
}
.empty {
  padding: 24px 0;
  color: #909399;
  text-align: center;
}
</style>
