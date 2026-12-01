<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { Notice, NoticeCreate } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { onMounted, reactive, ref } from "vue";

const items = ref<Notice[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const status = ref("");
const saving = ref(false);
const dialogVisible = ref(false);
const editing = ref<Notice | null>(null);

const form = reactive<NoticeCreate>({
  title: "",
  content: "",
  scope: "ALL",
  grade_code: "",
  class_code: "",
});

const scopeLabels: Record<string, string> = {
  ALL: "全校",
  GRADE: "年级",
  CLASS: "班级",
};

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.notices.list({
      page: page.value,
      page_size: pageSize.value,
      status: status.value || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "通知列表加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void load();
}

function openCreate(): void {
  editing.value = null;
  Object.assign(form, {
    title: "",
    content: "",
    scope: "ALL",
    grade_code: "",
    class_code: "",
  });
  dialogVisible.value = true;
}

function openEdit(notice: Notice): void {
  editing.value = notice;
  Object.assign(form, {
    title: notice.title,
    content: notice.content,
    scope: notice.scope,
    grade_code: notice.grade_code ?? "",
    class_code: notice.class_code ?? "",
  });
  dialogVisible.value = true;
}

function validate(): boolean {
  if (!form.title.trim() || !form.content.trim()) {
    ElMessage.warning("请填写标题和内容");
    return false;
  }
  if (form.scope === "GRADE" && !form.grade_code?.trim()) {
    ElMessage.warning("请填写年级代码");
    return false;
  }
  if (form.scope === "CLASS" && !form.class_code?.trim()) {
    ElMessage.warning("请填写班级代码");
    return false;
  }
  return true;
}

async function submit(): Promise<void> {
  if (!validate()) return;
  const payload: NoticeCreate = {
    title: form.title.trim(),
    content: form.content.trim(),
    scope: form.scope,
    grade_code: form.grade_code?.trim() || null,
    class_code: form.class_code?.trim() || null,
  };
  saving.value = true;
  try {
    if (editing.value) {
      await api.notices.update(editing.value.id, payload);
      ElMessage.success("通知已更新");
    } else {
      await api.notices.create(payload);
      ElMessage.success("通知已发布");
      page.value = 1;
    }
    dialogVisible.value = false;
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "保存失败");
  } finally {
    saving.value = false;
  }
}

async function withdraw(notice: Notice): Promise<void> {
  try {
    await ElMessageBox.confirm(`确定撤回「${notice.title}」吗？学生将不再看到该通知。`, "撤回通知", {
      type: "warning",
    });
  } catch {
    return;
  }
  try {
    await api.notices.withdraw(notice.id);
    ElMessage.success("已撤回");
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "撤回失败");
  }
}

function scopeText(notice: Notice): string {
  if (notice.scope === "GRADE") return `年级 ${notice.grade_code ?? "-"}`;
  if (notice.scope === "CLASS") return `班级 ${notice.class_code ?? "-"}`;
  return "全校";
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
          <div class="title">通知公告</div>
          <div class="meta">面向全校、年级或班级发布通知，支持撤回与已读统计</div>
        </div>
        <el-button type="primary" @click="openCreate">发布通知</el-button>
      </div>
    </template>

    <div class="filters">
      <el-select v-model="status" clearable placeholder="全部状态" class="filter" @change="search">
        <el-option label="已发布" value="PUBLISHED" />
        <el-option label="已撤回" value="WITHDRAWN" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
      <el-table-column label="范围" width="150">
        <template #default="{ row }">{{ scopeText(row) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'PUBLISHED' ? 'success' : 'info'">
            {{ row.status === "PUBLISHED" ? "已发布" : "已撤回" }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="publisher_name" label="发布人" width="120">
        <template #default="{ row }">{{ row.publisher_name || "-" }}</template>
      </el-table-column>
      <el-table-column prop="read_count" label="已读人数" width="100" />
      <el-table-column label="发布时间" width="170">
        <template #default="{ row }">{{ formatTime(row.published_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button
            v-if="row.status === 'PUBLISHED'"
            link
            type="danger"
            @click="withdraw(row)"
          >
            撤回
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!loading && !items.length" description="暂无通知" />
    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      @current-change="load"
    />
  </el-card>

  <el-dialog v-model="dialogVisible" :title="editing ? '编辑通知' : '发布通知'" width="560px">
    <el-form label-width="80px">
      <el-form-item label="标题" required>
        <el-input v-model="form.title" maxlength="120" show-word-limit />
      </el-form-item>
      <el-form-item label="内容" required>
        <el-input v-model="form.content" type="textarea" :rows="6" maxlength="5000" show-word-limit />
      </el-form-item>
      <el-form-item label="范围">
        <el-radio-group v-model="form.scope">
          <el-radio value="ALL">全校</el-radio>
          <el-radio value="GRADE">年级</el-radio>
          <el-radio value="CLASS">班级</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.scope !== 'ALL'" label="年级">
        <el-input v-model="form.grade_code" placeholder="如 C2" />
      </el-form-item>
      <el-form-item v-if="form.scope === 'CLASS'" label="班级">
        <el-input v-model="form.class_code" placeholder="如 C2-1" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ editing ? "保存" : "发布" }}
      </el-button>
    </template>
  </el-dialog>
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
  margin-bottom: 12px;
}
.filter {
  width: 160px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
