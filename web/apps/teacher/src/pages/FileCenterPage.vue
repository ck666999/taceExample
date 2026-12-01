<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { FileItem } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import type { UploadRawFile } from "element-plus";
import { onMounted, ref } from "vue";

const items = ref<FileItem[]>([]);
const loading = ref(false);
const uploading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const bizType = ref("");
const keyword = ref("");
const uploadBizType = ref<"LESSON_PLAN" | "IMPORT" | "OTHER">("OTHER");

const bizLabels: Record<string, string> = {
  LESSON_PLAN: "教案",
  IMPORT: "导入",
  OTHER: "其他",
};

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.files.list({
      page: page.value,
      page_size: pageSize.value,
      biz_type: bizType.value || undefined,
      keyword: keyword.value.trim() || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "文件列表加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void load();
}

async function handleUpload(file: UploadRawFile): Promise<boolean> {
  uploading.value = true;
  try {
    await api.files.upload(file, uploadBizType.value);
    ElMessage.success("上传成功");
    page.value = 1;
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "上传失败");
  } finally {
    uploading.value = false;
  }
  return false;
}

async function download(file: FileItem): Promise<void> {
  try {
    const { blob, filename } = await api.files.download(file.file_id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename && filename !== "export.xlsx" ? filename : file.name;
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "下载失败");
  }
}

async function remove(file: FileItem): Promise<void> {
  try {
    await ElMessageBox.confirm(`确定删除「${file.name}」吗？`, "删除文件", {
      type: "warning",
    });
  } catch {
    return;
  }
  try {
    await api.files.remove(file.file_id);
    ElMessage.success("已删除");
    if (items.value.length === 1 && page.value > 1) page.value -= 1;
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "删除失败");
  }
}

function formatSize(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(2)} MB`;
}

function formatTime(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "-";
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <div>
          <div class="title">文件中心</div>
          <div class="meta">教案、导入文件与其他附件的统一管理</div>
        </div>
        <div class="upload">
          <el-select v-model="uploadBizType" class="biz-select">
            <el-option label="教案" value="LESSON_PLAN" />
            <el-option label="导入" value="IMPORT" />
            <el-option label="其他" value="OTHER" />
          </el-select>
          <el-upload
            :show-file-list="false"
            :before-upload="handleUpload"
            accept=".pdf,.docx,.xlsx,.png,.jpg,.jpeg,.csv"
          >
            <el-button type="primary" :loading="uploading">上传文件</el-button>
          </el-upload>
        </div>
      </div>
    </template>

    <div class="filters">
      <el-select v-model="bizType" clearable placeholder="全部用途" class="filter" @change="search">
        <el-option v-for="(label, key) in bizLabels" :key="key" :label="label" :value="key" />
      </el-select>
      <el-input
        v-model="keyword"
        clearable
        placeholder="按文件名搜索"
        class="filter"
        @keyup.enter="search"
      />
      <el-button type="primary" @click="search">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="file_id" label="文件 ID" width="90" />
      <el-table-column prop="name" label="文件名" min-width="220" show-overflow-tooltip />
      <el-table-column label="用途" width="100">
        <template #default="{ row }">
          <el-tag size="small">{{ bizLabels[row.biz_type] ?? row.biz_type }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="110">
        <template #default="{ row }">{{ formatSize(row.size) }}</template>
      </el-table-column>
      <el-table-column prop="content_type" label="类型" min-width="160" show-overflow-tooltip />
      <el-table-column prop="uploaded_by" label="上传人 ID" width="110">
        <template #default="{ row }">{{ row.uploaded_by ?? "-" }}</template>
      </el-table-column>
      <el-table-column label="上传时间" width="170">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="download(row)">下载</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!loading && !items.length" description="暂无文件" />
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
.upload {
  display: flex;
  align-items: center;
  gap: 8px;
}
.biz-select {
  width: 110px;
}
.filters {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.filter {
  width: 200px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
