<script setup lang="ts">
import type { KnowledgePoint } from "@ejqw/api-client";
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, onMounted, reactive, ref } from "vue";

import { useKnowledgeStore } from "../stores/knowledge";

const store = useKnowledgeStore();
const dialogVisible = ref(false);
const editingId = ref<number | null>(null);
const submitting = ref(false);

const form = reactive({
  code: "",
  name: "",
  subject: "MATH",
  parent_id: null as number | null,
  is_atomic: false,
});

const parentOptions = computed(() =>
  store.items.filter((item) => item.id !== editingId.value),
);

onMounted(() => {
  void store.fetch();
});

function openCreate(): void {
  editingId.value = null;
  form.code = "";
  form.name = "";
  form.subject = "MATH";
  form.parent_id = null;
  form.is_atomic = false;
  dialogVisible.value = true;
}

function openEdit(row: KnowledgePoint): void {
  editingId.value = row.id;
  form.code = row.code;
  form.name = row.name;
  form.subject = row.subject;
  form.parent_id = row.parent_id;
  form.is_atomic = row.is_atomic;
  dialogVisible.value = true;
}

async function submit(): Promise<void> {
  if (!form.code.trim() || !form.name.trim() || !form.subject.trim()) {
    ElMessage.warning("编码、名称、学科均为必填");
    return;
  }
  submitting.value = true;
  try {
    const body = {
      code: form.code.trim(),
      name: form.name.trim(),
      subject: form.subject.trim(),
      parent_id: form.parent_id,
      is_atomic: form.is_atomic,
    };
    if (editingId.value) {
      await store.update(editingId.value, body);
      ElMessage.success("已更新");
    } else {
      await store.create(body);
      ElMessage.success("已创建");
    }
    dialogVisible.value = false;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "保存失败");
  } finally {
    submitting.value = false;
  }
}

async function remove(row: KnowledgePoint): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除知识点「${row.name}」？`, "提示", {
      type: "warning",
    });
  } catch {
    return;
  }
  try {
    await store.remove(row.id);
    ElMessage.success("已删除");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "删除失败");
  }
}

async function refresh(): Promise<void> {
  await store.fetch();
}

function handleSizeChange(size: number): void {
  store.pageSize = size;
  store.page = 1;
  void store.fetch();
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="header">
        <span class="title">知识点管理</span>
        <div>
          <el-button @click="refresh">刷新</el-button>
          <el-button type="primary" @click="openCreate">新建知识点</el-button>
        </div>
      </div>
    </template>

    <el-table v-loading="store.loading" :data="store.items" border>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="code" label="编码" width="150" />
      <el-table-column prop="name" label="名称" min-width="180" />
      <el-table-column prop="subject" label="学科" width="100" />
      <el-table-column prop="parent_id" label="父节点" width="100" />
      <el-table-column prop="level" label="层级" width="80" />
      <el-table-column label="原子" width="80">
        <template #default="{ row }">{{ row.is_atomic ? "是" : "否" }}</template>
      </el-table-column>
      <el-table-column label="操作" width="150">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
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
      @size-change="handleSizeChange"
    />

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑知识点' : '新建知识点'"
      width="480px"
    >
      <el-form label-width="80px">
        <el-form-item label="编码" required>
          <el-input v-model="form.code" placeholder="如 MATH-KP1" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="如 一元一次方程" />
        </el-form-item>
        <el-form-item label="学科" required>
          <el-input v-model="form.subject" placeholder="如 MATH" />
        </el-form-item>
        <el-form-item label="父节点">
          <el-select v-model="form.parent_id" clearable placeholder="无（根节点）" style="width: 100%">
            <el-option
              v-for="item in parentOptions"
              :key="item.id"
              :label="`${item.name}（${item.code}）`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="原子知识点">
          <el-switch v-model="form.is_atomic" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </el-card>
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
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
