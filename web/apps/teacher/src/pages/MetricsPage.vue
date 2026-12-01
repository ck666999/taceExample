<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Metrics } from "@ejqw/api-client";
import { onMounted, ref } from "vue";

const metrics = ref<Metrics | null>(null);
const loading = ref(false);
const forbidden = ref(false);
const error = ref("");

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  forbidden.value = false;
  try {
    metrics.value = await api.admin.metricsOverview();
  } catch (err) {
    const message = err instanceof Error ? err.message : "指标加载失败";
    if (message.includes("权限") || message.includes("403")) {
      forbidden.value = true;
    } else {
      error.value = message;
    }
  } finally {
    loading.value = false;
  }
}

function cards(data: Metrics) {
  return [
    { label: "活跃用户", value: data.active_users, unit: "人" },
    { label: "题目生成量", value: data.questions_created, unit: "道" },
    { label: "试卷数", value: data.papers_created, unit: "份" },
    { label: "已发布成绩考试", value: data.exams_graded, unit: "场" },
    { label: "平均响应时延", value: data.avg_first_token_ms, unit: "ms" },
    { label: "模型成本", value: data.cost_cny.toFixed(2), unit: "元" },
  ];
}
</script>

<template>
  <el-card v-loading="loading" shadow="never">
    <template #header>
      <div>
        <div class="title">指标总览</div>
        <div class="meta">使用量、生成量、时延与成本（仅管理员可见）</div>
      </div>
    </template>

    <el-result
      v-if="forbidden"
      icon="warning"
      title="无权访问"
      sub-title="当前账号不是管理员，无法查看指标总览"
    />
    <el-result v-else-if="error" icon="error" title="加载失败" :sub-title="error">
      <template #extra>
        <el-button type="primary" @click="load">重试</el-button>
      </template>
    </el-result>
    <div v-else-if="metrics" class="grid">
      <div v-for="card in cards(metrics)" :key="card.label" class="stat">
        <div class="stat-label">{{ card.label }}</div>
        <div class="stat-value">
          {{ card.value }}
          <span class="unit">{{ card.unit }}</span>
        </div>
      </div>
    </div>
    <el-empty v-else description="暂无指标数据" />
  </el-card>
</template>

<style scoped>
.title {
  font-weight: 600;
}
.meta {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 16px;
}
.stat {
  padding: 20px;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  background: #fafafa;
}
.stat-label {
  color: #909399;
  font-size: 13px;
}
.stat-value {
  margin-top: 10px;
  color: #303133;
  font-size: 30px;
  font-weight: 700;
}
.unit {
  margin-left: 4px;
  color: #909399;
  font-size: 13px;
  font-weight: 400;
}
</style>
