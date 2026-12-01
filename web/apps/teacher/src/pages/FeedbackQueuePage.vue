<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { FeedbackItem } from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { onMounted, ref } from "vue";

const items = ref<FeedbackItem[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const status = ref<"" | "PENDING" | "PROCESSED">("PENDING");
const processing = ref<number | null>(null);

const typeLabels: Record<string, string> = {
  ACCURATE: "准确",
  INACCURATE: "不准确",
  CORRECTION: "纠错",
};

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.xoe.feedbacks({
      page: page.value,
      page_size: pageSize.value,
      status: status.value || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "反馈列表加载失败");
  } finally {
    loading.value = false;
  }
}

async function process(item: FeedbackItem): Promise<void> {
  processing.value = item.feedback_id;
  try {
    await api.xoe.processFeedback(item.feedback_id);
    item.status = "PROCESSED";
    ElMessage.success("已标记为处理完成");
    if (status.value === "PENDING") await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "处理失败");
  } finally {
    processing.value = null;
  }
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString();
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <div>
          <div class="title">小E 反馈处理</div>
          <div class="meta">按学生反馈核查 AI 回答，处理后可追溯到原消息</div>
        </div>
        <el-select v-model="status" class="filter" @change="page = 1; load()">
          <el-option label="待处理" value="PENDING" />
          <el-option label="已处理" value="PROCESSED" />
          <el-option label="全部" value="" />
        </el-select>
      </div>
    </template>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="feedback_id" label="反馈 ID" width="90" />
      <el-table-column prop="message_id" label="消息 ID" width="90" />
      <el-table-column label="类型" width="90">
        <template #default="{ row }">
          <el-tag :type="row.type === 'INACCURATE' ? 'danger' : row.type === 'CORRECTION' ? 'warning' : 'success'">
            {{ typeLabels[row.type] ?? row.type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.status === 'PROCESSED' ? 'info' : 'warning'">
            {{ row.status === 'PROCESSED' ? "已处理" : "待处理" }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="message_content" label="原回答" min-width="240" show-overflow-tooltip />
      <el-table-column prop="reason" label="反馈说明" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.reason || "-" }}</template>
      </el-table-column>
      <el-table-column prop="correction" label="纠错内容" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.correction || "-" }}</template>
      </el-table-column>
      <el-table-column label="提交时间" width="170">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="row.status === 'PENDING'"
            link
            type="primary"
            :loading="processing === row.feedback_id"
            @click="process(row)"
          >
            标记已处理
          </el-button>
          <span v-else class="done">已处理</span>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!loading && !items.length" description="暂无反馈" />
    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      @current-change="load"
    />
  </el-card>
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
.filter {
  width: 120px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
.done {
  color: #909399;
  font-size: 13px;
}
</style>
