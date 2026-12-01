<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Task, TaskStatus } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { onMounted, ref } from "vue";

const tasks = ref<Task[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const status = ref<"" | TaskStatus>("");
const bizType = ref("");
const detailVisible = ref(false);
const detail = ref<Task | null>(null);
const detailLoading = ref(false);
const retrying = ref<number | null>(null);

const statusLabels: Record<string, string> = {
  PENDING: "排队中",
  RUNNING: "执行中",
  SUCCESS: "成功",
  FAILED: "失败",
  CANCELED: "已取消",
};

const statusTypes: Record<string, "success" | "warning" | "danger" | "info" | "primary"> = {
  PENDING: "info",
  RUNNING: "primary",
  SUCCESS: "success",
  FAILED: "danger",
  CANCELED: "warning",
};

const bizTypes = ["QUESTION_GENERATE", "QUESTION_IMPORT", "GRADING", "FILE_PARSE"];

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.tasks.list({
      page: page.value,
      page_size: pageSize.value,
      status: status.value || undefined,
      biz_type: bizType.value || undefined,
    });
    tasks.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "任务列表加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void load();
}

async function openDetail(task: Task): Promise<void> {
  detailVisible.value = true;
  detailLoading.value = true;
  detail.value = task;
  try {
    detail.value = await api.tasks.get(task.id);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "任务详情加载失败");
  } finally {
    detailLoading.value = false;
  }
}

async function retry(task: Task): Promise<void> {
  retrying.value = task.id;
  try {
    await api.tasks.retry(task.id);
    ElMessage.success("任务已重新提交");
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "重试失败");
  } finally {
    retrying.value = null;
  }
}

function formatTime(value?: string | null): string {
  return value ? new Date(value).toLocaleString() : "-";
}

function formatJson(value: Record<string, unknown> | null): string {
  return value ? JSON.stringify(value, null, 2) : "-";
}

function canRetry(task: Task): boolean {
  return task.status === "FAILED" || task.status === "CANCELED";
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <div>
          <div class="title">任务中心</div>
          <div class="meta">查看出题、导入、阅卷等异步任务，失败可重试</div>
        </div>
        <div class="filters">
          <el-select v-model="status" clearable placeholder="全部状态" class="filter" @change="search">
            <el-option v-for="(label, key) in statusLabels" :key="key" :label="label" :value="key" />
          </el-select>
          <el-select
            v-model="bizType"
            clearable
            filterable
            allow-create
            placeholder="全部业务类型"
            class="filter"
            @change="search"
          >
            <el-option v-for="item in bizTypes" :key="item" :label="item" :value="item" />
          </el-select>
          <el-button type="primary" @click="search">查询</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="loading" :data="tasks" border>
      <el-table-column prop="id" label="任务 ID" width="90" />
      <el-table-column prop="biz_type" label="业务类型" width="170" />
      <el-table-column prop="biz_key" label="业务键" min-width="140" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTypes[row.status] ?? 'info'">
            {{ statusLabels[row.status] ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="retry_cnt" label="重试次数" width="100" />
      <el-table-column prop="error_msg" label="错误信息" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ row.error_msg || "-" }}</template>
      </el-table-column>
      <el-table-column label="创建时间" width="170">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="完成时间" width="170">
        <template #default="{ row }">{{ formatTime(row.finished_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openDetail(row)">详情</el-button>
          <el-button
            v-if="canRetry(row)"
            link
            type="warning"
            :loading="retrying === row.id"
            @click="retry(row)"
          >
            重试
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!loading && !tasks.length" description="暂无任务" />
    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      @current-change="load"
    />
  </el-card>

  <el-drawer v-model="detailVisible" title="任务详情" size="480px">
    <div v-loading="detailLoading">
      <template v-if="detail">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="任务 ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="业务类型">{{ detail.biz_type }}</el-descriptions-item>
          <el-descriptions-item label="业务键">{{ detail.biz_key }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ statusLabels[detail.status] ?? detail.status }}
          </el-descriptions-item>
          <el-descriptions-item label="重试次数">{{ detail.retry_cnt }}</el-descriptions-item>
          <el-descriptions-item label="错误信息">{{ detail.error_msg || "-" }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ formatTime(detail.started_at) }}</el-descriptions-item>
          <el-descriptions-item label="完成时间">{{ formatTime(detail.finished_at) }}</el-descriptions-item>
        </el-descriptions>
        <div class="json-block">
          <div class="json-title">请求参数</div>
          <pre>{{ formatJson(detail.payload_json) }}</pre>
        </div>
        <div class="json-block">
          <div class="json-title">执行结果</div>
          <pre>{{ formatJson(detail.result_json) }}</pre>
        </div>
      </template>
    </div>
  </el-drawer>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-weight: 600;
}
.meta {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
}
.filters {
  display: flex;
  gap: 8px;
}
.filter {
  width: 170px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.json-block {
  margin-top: 16px;
}
.json-title {
  margin-bottom: 6px;
  color: #606266;
  font-size: 13px;
  font-weight: 600;
}
pre {
  margin: 0;
  padding: 12px;
  overflow-x: auto;
  background: #f5f7fa;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.6;
}
</style>
