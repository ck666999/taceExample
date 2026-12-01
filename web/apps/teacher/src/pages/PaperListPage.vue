<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Paper, PaperStatus } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();
const items = ref<Paper[]>([]);
const loading = ref(false);
const submitting = ref(false);
const dialogVisible = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const filters = reactive({ status: "", keyword: "" });
const form = reactive({ name: "", description: "", grade: "C2", subject: "MATH" });

const statusLabels: Record<PaperStatus, string> = {
  DRAFT: "草稿",
  PUBLISHED: "已发布",
  ARCHIVED: "已作废",
};
const statusTypes: Record<PaperStatus, "info" | "success" | "danger"> = {
  DRAFT: "info",
  PUBLISHED: "success",
  ARCHIVED: "danger",
};

onMounted(() => {
  void fetchPapers();
});

async function fetchPapers(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.papers.list({
      page: page.value,
      page_size: pageSize.value,
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "试卷加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void fetchPapers();
}

function reset(): void {
  filters.status = "";
  filters.keyword = "";
  search();
}

function openCreate(): void {
  form.name = "";
  form.description = "";
  form.grade = "C2";
  form.subject = "MATH";
  dialogVisible.value = true;
}

async function createPaper(): Promise<void> {
  if (!form.name.trim() || !form.grade.trim() || !form.subject.trim()) {
    ElMessage.warning("请填写试卷名称、年级和学科");
    return;
  }
  submitting.value = true;
  try {
    const paper = await api.papers.create({
      name: form.name.trim(),
      description: form.description.trim() || undefined,
      grade: form.grade.trim(),
      subject: form.subject.trim(),
    });
    dialogVisible.value = false;
    ElMessage.success("试卷已创建，请继续组卷");
    await router.push(`/papers/${paper.id}/edit`);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "创建失败");
  } finally {
    submitting.value = false;
  }
}

async function publish(row: Paper): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认发布试卷「${row.name}」？发布后将不能修改题目。`, "发布试卷", {
      type: "warning",
    });
    await api.papers.publish(row.id);
    ElMessage.success("已发布");
    await fetchPapers();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "发布失败");
  }
}

async function exportPaper(row: Paper): Promise<void> {
  try {
    const { blob, filename } = await api.papers.export(row.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
    ElMessage.success("Word 试卷已导出");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "导出失败");
  }
}

async function duplicatePaper(row: Paper): Promise<void> {
  try {
    const copy = await api.papers.duplicate(row.id);
    ElMessage.success(`已复制为「${copy.name}」`);
    await fetchPapers();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "复制失败");
  }
}

async function archivePaper(row: Paper): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认作废试卷「${row.name}」？`, "作废试卷", {
      type: "warning",
    });
    await api.papers.archive(row.id);
    ElMessage.success("已作废");
    await fetchPapers();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "作废失败");
  }
}

async function deletePaper(row: Paper): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除草稿试卷「${row.name}」？`, "删除试卷", {
      type: "warning",
    });
    await api.papers.remove(row.id);
    ElMessage.success("已删除");
    await fetchPapers();
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error instanceof Error ? error.message : "删除失败");
  }
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <span class="title">试卷管理</span>
        <el-button type="primary" @click="openCreate">新建试卷</el-button>
      </div>
    </template>

    <el-form :inline="true" class="filters">
      <el-form-item label="状态">
        <el-select v-model="filters.status" placeholder="全部" clearable style="width: 130px">
          <el-option label="草稿" value="DRAFT" />
          <el-option label="已发布" value="PUBLISHED" />
          <el-option label="已作废" value="ARCHIVED" />
        </el-select>
      </el-form-item>
      <el-form-item label="关键词">
        <el-input v-model="filters.keyword" placeholder="试卷名称" clearable @keyup.enter="search" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </el-form-item>
    </el-form>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="name" label="试卷名称" min-width="220" show-overflow-tooltip />
      <el-table-column prop="grade" label="年级" width="90" />
      <el-table-column prop="subject" label="学科" width="100" />
      <el-table-column prop="total_score" label="总分" width="100" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTypes[row.status as PaperStatus]">
            {{ statusLabels[row.status as PaperStatus] }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="360" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="router.push(`/papers/${row.id}/edit`)">
            {{ row.status === "DRAFT" ? "组卷" : "查看" }}
          </el-button>
          <el-button v-if="row.status === 'DRAFT'" link type="success" @click="publish(row)">
            发布
          </el-button>
          <el-button link type="primary" @click="duplicatePaper(row)">复制</el-button>
          <el-button link @click="exportPaper(row)">导出 Word</el-button>
          <el-button
            v-if="row.status !== 'ARCHIVED'"
            link
            type="warning"
            @click="archivePaper(row)"
          >
            作废
          </el-button>
          <el-button v-if="row.status === 'DRAFT'" link type="danger" @click="deletePaper(row)">
            删除
          </el-button>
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
      @current-change="fetchPapers"
      @size-change="search"
    />
  </el-card>

  <el-dialog v-model="dialogVisible" title="新建试卷" width="520px">
    <el-form label-width="90px">
      <el-form-item label="试卷名称" required>
        <el-input v-model="form.name" maxlength="128" show-word-limit placeholder="请输入试卷名称" />
      </el-form-item>
      <el-form-item label="年级" required>
        <el-input v-model="form.grade" placeholder="如 C2" />
      </el-form-item>
      <el-form-item label="学科" required>
        <el-input v-model="form.subject" placeholder="如 MATH" />
      </el-form-item>
      <el-form-item label="试卷说明">
        <el-input v-model="form.description" type="textarea" :rows="3" maxlength="255" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="createPaper">创建并组卷</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.title {
  font-weight: 600;
}
.filters {
  margin-bottom: 8px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
