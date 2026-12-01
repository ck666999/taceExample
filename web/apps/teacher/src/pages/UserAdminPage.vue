<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type {
  AdminUser,
  AdminUserCreate,
  AdminUserUpdate,
  UserOptions,
} from "@ejqw/api-client";
import { ElMessage } from "element-plus";
import { onMounted, reactive, ref } from "vue";

const items = ref<AdminUser[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const options = ref<UserOptions>({ roles: [], grades: [], classes: [] });
const filters = reactive({ keyword: "", role: "", status: "", classCode: "" });

const createVisible = ref(false);
const editVisible = ref(false);
const resetVisible = ref(false);
const saving = ref(false);
const current = ref<AdminUser | null>(null);
const resetPassword = ref("");

const createForm = reactive<AdminUserCreate>({
  account: "",
  password: "",
  name: "",
  role: "STUDENT",
  grade_code: "",
  class_code: "",
  status: 1,
});

const editForm = reactive<AdminUserUpdate>({
  name: "",
  role: "STUDENT",
  grade_code: "",
  class_code: "",
  status: 1,
});

const roleLabels: Record<string, string> = {
  ADMIN: "管理员",
  TEACHER: "教师",
  STUDENT: "学生",
};

onMounted(async () => {
  await Promise.all([load(), loadOptions()]);
});

async function loadOptions(): Promise<void> {
  try {
    options.value = await api.admin.userOptions();
  } catch {
    options.value = { roles: ["ADMIN", "TEACHER", "STUDENT"], grades: [], classes: [] };
  }
}

async function load(): Promise<void> {
  loading.value = true;
  try {
    const data = await api.admin.users({
      page: page.value,
      page_size: pageSize.value,
      role: filters.role || undefined,
      status: filters.status === "" ? undefined : Number(filters.status),
      keyword: filters.keyword.trim() || undefined,
      class_code: filters.classCode || undefined,
    });
    items.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "用户列表加载失败");
  } finally {
    loading.value = false;
  }
}

function search(): void {
  page.value = 1;
  void load();
}

function openCreate(): void {
  Object.assign(createForm, {
    account: "",
    password: "",
    name: "",
    role: "STUDENT",
    grade_code: "",
    class_code: "",
    status: 1,
  });
  createVisible.value = true;
}

async function submitCreate(): Promise<void> {
  if (!createForm.account.trim() || !createForm.password || !createForm.name.trim()) {
    ElMessage.warning("请填写账号、密码和姓名");
    return;
  }
  saving.value = true;
  try {
    await api.admin.createUser({
      ...createForm,
      account: createForm.account.trim(),
      name: createForm.name.trim(),
      grade_code: createForm.grade_code || null,
      class_code: createForm.class_code || null,
    });
    ElMessage.success("用户已创建");
    createVisible.value = false;
    page.value = 1;
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "创建失败");
  } finally {
    saving.value = false;
  }
}

function openEdit(user: AdminUser): void {
  current.value = user;
  Object.assign(editForm, {
    name: user.name,
    role: user.role,
    grade_code: user.grade_code ?? "",
    class_code: user.class_code ?? "",
    status: user.status,
  });
  editVisible.value = true;
}

async function submitEdit(): Promise<void> {
  if (!current.value) return;
  if (!editForm.name?.trim()) {
    ElMessage.warning("姓名不能为空");
    return;
  }
  saving.value = true;
  try {
    await api.admin.updateUser(current.value.id, {
      ...editForm,
      name: editForm.name.trim(),
      grade_code: editForm.grade_code || null,
      class_code: editForm.class_code || null,
    });
    ElMessage.success("用户已更新");
    editVisible.value = false;
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "更新失败");
  } finally {
    saving.value = false;
  }
}

async function toggleStatus(user: AdminUser): Promise<void> {
  try {
    await api.admin.updateUser(user.id, { status: user.status === 1 ? 0 : 1 });
    ElMessage.success(user.status === 1 ? "已禁用" : "已启用");
    await load();
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "操作失败");
  }
}

function openReset(user: AdminUser): void {
  current.value = user;
  resetPassword.value = "";
  resetVisible.value = true;
}

async function submitReset(): Promise<void> {
  if (!current.value) return;
  if (resetPassword.value.length < 6) {
    ElMessage.warning("密码至少 6 位");
    return;
  }
  saving.value = true;
  try {
    await api.admin.resetUserPassword(current.value.id, resetPassword.value);
    ElMessage.success("密码已重置");
    resetVisible.value = false;
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "重置失败");
  } finally {
    saving.value = false;
  }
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
          <div class="title">用户管理</div>
          <div class="meta">维护租户内的教师与学生账号、班级与状态</div>
        </div>
        <el-button type="primary" @click="openCreate">新建用户</el-button>
      </div>
    </template>

    <div class="filters">
      <el-input
        v-model="filters.keyword"
        clearable
        placeholder="账号或姓名"
        class="filter"
        @keyup.enter="search"
      />
      <el-select v-model="filters.role" clearable placeholder="全部角色" class="filter">
        <el-option
          v-for="role in options.roles"
          :key="role"
          :label="roleLabels[role] ?? role"
          :value="role"
        />
      </el-select>
      <el-select v-model="filters.status" clearable placeholder="全部状态" class="filter">
        <el-option label="启用" value="1" />
        <el-option label="禁用" value="0" />
      </el-select>
      <el-select v-model="filters.classCode" clearable filterable placeholder="全部班级" class="filter">
        <el-option v-for="item in options.classes" :key="item" :label="item" :value="item" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="items" border>
      <el-table-column prop="id" label="用户 ID" width="90" />
      <el-table-column prop="account" label="账号" width="140" />
      <el-table-column prop="name" label="姓名" width="120" />
      <el-table-column label="角色" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.role === 'ADMIN' ? 'danger' : row.role === 'TEACHER' ? 'warning' : 'success'">
            {{ roleLabels[row.role] ?? row.role }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="grade_code" label="年级" width="90">
        <template #default="{ row }">{{ row.grade_code || "-" }}</template>
      </el-table-column>
      <el-table-column prop="class_code" label="班级" width="110">
        <template #default="{ row }">{{ row.class_code || "-" }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 1 ? 'success' : 'info'">
            {{ row.status === 1 ? "启用" : "禁用" }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="最近登录" width="170">
        <template #default="{ row }">{{ formatTime(row.last_login_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="210" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="openReset(row)">重置密码</el-button>
          <el-button
            link
            :type="row.status === 1 ? 'danger' : 'success'"
            @click="toggleStatus(row)"
          >
            {{ row.status === 1 ? "禁用" : "启用" }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="!loading && !items.length" description="暂无用户" />
    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      @current-change="load"
    />
  </el-card>

  <el-dialog v-model="createVisible" title="新建用户" width="480px">
    <el-form label-width="80px">
      <el-form-item label="账号" required>
        <el-input v-model="createForm.account" placeholder="登录账号，租户内唯一" />
      </el-form-item>
      <el-form-item label="姓名" required>
        <el-input v-model="createForm.name" />
      </el-form-item>
      <el-form-item label="初始密码" required>
        <el-input v-model="createForm.password" type="password" show-password placeholder="至少 6 位" />
      </el-form-item>
      <el-form-item label="角色">
        <el-select v-model="createForm.role" class="full">
          <el-option
            v-for="role in options.roles"
            :key="role"
            :label="roleLabels[role] ?? role"
            :value="role"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="年级">
        <el-select
          v-model="createForm.grade_code"
          clearable
          filterable
          allow-create
          placeholder="如 C2"
          class="full"
        >
          <el-option v-for="item in options.grades" :key="item" :label="item" :value="item" />
        </el-select>
      </el-form-item>
      <el-form-item label="班级">
        <el-select
          v-model="createForm.class_code"
          clearable
          filterable
          allow-create
          placeholder="如 C2-1"
          class="full"
        >
          <el-option v-for="item in options.classes" :key="item" :label="item" :value="item" />
        </el-select>
      </el-form-item>
      <el-form-item label="状态">
        <el-switch v-model="createForm.status" :active-value="1" :inactive-value="0" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="createVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitCreate">创建</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="editVisible" title="编辑用户" width="480px">
    <el-form label-width="80px">
      <el-form-item label="账号">
        <el-input :model-value="current?.account" disabled />
      </el-form-item>
      <el-form-item label="姓名" required>
        <el-input v-model="editForm.name" />
      </el-form-item>
      <el-form-item label="角色">
        <el-select v-model="editForm.role" class="full">
          <el-option
            v-for="role in options.roles"
            :key="role"
            :label="roleLabels[role] ?? role"
            :value="role"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="年级">
        <el-select
          v-model="editForm.grade_code"
          clearable
          filterable
          allow-create
          placeholder="如 C2"
          class="full"
        >
          <el-option v-for="item in options.grades" :key="item" :label="item" :value="item" />
        </el-select>
      </el-form-item>
      <el-form-item label="班级">
        <el-select
          v-model="editForm.class_code"
          clearable
          filterable
          allow-create
          placeholder="如 C2-1"
          class="full"
        >
          <el-option v-for="item in options.classes" :key="item" :label="item" :value="item" />
        </el-select>
      </el-form-item>
      <el-form-item label="状态">
        <el-switch v-model="editForm.status" :active-value="1" :inactive-value="0" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="editVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="resetVisible" title="重置密码" width="420px">
    <el-form label-width="80px">
      <el-form-item label="账号">
        <el-input :model-value="current?.account" disabled />
      </el-form-item>
      <el-form-item label="新密码" required>
        <el-input v-model="resetPassword" type="password" show-password placeholder="至少 6 位" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="resetVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitReset">确认重置</el-button>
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
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.filter {
  width: 170px;
}
.full {
  width: 100%;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
