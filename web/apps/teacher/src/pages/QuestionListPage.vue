<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Question, QuestionStats } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { useQuestionStore } from "../stores/question";

const router = useRouter();
const store = useQuestionStore();
const stats = ref<QuestionStats | null>(null);
const statsVisible = ref(false);

const typeOptions = [
  { value: "SINGLE", label: "单选" },
  { value: "MULTI", label: "多选" },
  { value: "JUDGE", label: "判断" },
  { value: "FILL", label: "填空" },
  { value: "SHORT", label: "简答" },
  { value: "CALC", label: "计算" },
];
const qualityOptions = ["PENDING", "PASS", "LOW", "REVIEWING"];

onMounted(() => {
  void store.fetch();
});

function search(): void {
  store.page = 1;
  void store.fetch();
}

function reset(): void {
  store.resetFilters();
  void store.fetch();
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString();
}

function formatMap(map?: Record<string, number>): string {
  if (!map) return "-";
  const entries = Object.entries(map);
  return entries.length ? entries.map(([key, value]) => `${key}: ${value}`).join(" / ") : "-";
}

async function remove(row: Question): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除题目 #${row.id}？`, "提示", { type: "warning" });
  } catch {
    return;
  }
  await store.remove(row.id);
  ElMessage.success("已删除");
}

async function publish(row: Question): Promise<void> {
  try {
    await store.publish(row.id);
    ElMessage.success("已发布");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "发布失败");
  }
}

async function archive(row: Question): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认作废题目 #${row.id}？`, "提示", { type: "warning" });
  } catch {
    return;
  }
  try {
    await store.archive(row.id);
    ElMessage.success("已作废");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "作废失败");
  }
}

async function exportQuestions(format: "xlsx" | "docx"): Promise<void> {
  try {
    await store.exportQuestions(format);
    ElMessage.success("导出已开始");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "导出失败");
  }
}

async function openStats(): Promise<void> {
  const params: Record<string, unknown> = {};
  if (store.filters.subject) params.subject = store.filters.subject;
  if (store.filters.grade) params.grade = store.filters.grade;
  stats.value = await api.questions.stats(params);
  statsVisible.value = true;
}
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <el-form :inline="true" class="filters">
        <el-form-item label="学科">
          <el-input v-model="store.filters.subject" placeholder="如 MATH" clearable />
        </el-form-item>
        <el-form-item label="年级">
          <el-input v-model="store.filters.grade" placeholder="如 C2" clearable />
        </el-form-item>
        <el-form-item label="题型">
          <el-select v-model="store.filters.type" placeholder="全部" clearable style="width: 120px">
            <el-option
              v-for="item in typeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="质量">
          <el-select
            v-model="store.filters.quality_status"
            placeholder="全部"
            clearable
            style="width: 130px"
          >
            <el-option v-for="item in qualityOptions" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词">
          <el-input
            v-model="store.filters.keyword"
            placeholder="题干包含"
            clearable
            @keyup.enter="search"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="search">查询</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>

      <div class="toolbar">
        <el-button type="primary" @click="router.push('/questions/new')">新建题目</el-button>
        <el-button type="success" @click="router.push('/questions/generate')">AI 出题</el-button>
        <el-button @click="router.push('/questions/import')">批量导入</el-button>
        <el-button @click="exportQuestions('xlsx')">导出 Excel</el-button>
        <el-button @click="exportQuestions('docx')">导出 Word</el-button>
        <el-button @click="openStats">统计</el-button>
      </div>

      <el-table v-loading="store.loading" :data="store.items" border>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="stem" label="题干" min-width="260" show-overflow-tooltip />
        <el-table-column prop="subject" label="学科" width="90" />
        <el-table-column prop="grade" label="年级" width="80" />
        <el-table-column prop="type" label="题型" width="90" />
        <el-table-column label="难度" width="90">
          <template #default="{ row }">{{ Math.round(row.difficulty * 100) }}%</template>
        </el-table-column>
        <el-table-column prop="quality_status" label="质量" width="110" />
        <el-table-column prop="publish_status" label="状态" width="110" />
        <el-table-column label="创建时间" width="180">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="router.push(`/questions/${row.id}`)">
              查看
            </el-button>
            <el-button link type="primary" @click="router.push(`/questions/${row.id}/edit`)">
              编辑
            </el-button>
            <el-button
              v-if="['PENDING', 'REVIEWING'].includes(row.quality_status)"
              link
              type="warning"
              @click="router.push(`/questions/${row.id}`)"
            >
              去审核
            </el-button>
            <el-button
              v-if="row.publish_status === 'DRAFT' && row.quality_status === 'PASS'"
              link
              type="success"
              @click="publish(row)"
            >
              发布
            </el-button>
            <el-button v-if="row.publish_status !== 'ARCHIVED'" link type="warning" @click="archive(row)">
              作废
            </el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="store.page"
        v-model:page-size="store.pageSize"
        class="pager"
        layout="total, sizes, prev, pager, next"
        :page-sizes="[10, 20, 50]"
        :total="store.total"
        @current-change="store.fetch"
        @size-change="search"
      />
    </el-card>

    <el-dialog v-model="statsVisible" title="题库统计" width="520px">
      <el-descriptions v-if="stats" :column="1" border>
        <el-descriptions-item label="总题数">{{ stats.total }}</el-descriptions-item>
        <el-descriptions-item label="发布状态">
          {{ formatMap(stats.by_publish_status) }}
        </el-descriptions-item>
        <el-descriptions-item label="质量状态">
          {{ formatMap(stats.by_quality_status) }}
        </el-descriptions-item>
        <el-descriptions-item label="题型">{{ formatMap(stats.by_type) }}</el-descriptions-item>
        <el-descriptions-item label="难度">
          {{ formatMap(stats.by_difficulty) }}
        </el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.filters {
  margin-bottom: 8px;
}
.toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
