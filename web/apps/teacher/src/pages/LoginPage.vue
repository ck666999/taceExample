<script setup lang="ts">
import { ElMessage } from "element-plus";
import { reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { homeForRole } from "../router";
import { useAuthStore } from "../stores/auth";

const router = useRouter();
const route = useRoute();
const auth = useAuthStore();
const loading = ref(false);
const form = reactive({ account: "", password: "" });

async function submit(): Promise<void> {
  if (!form.account.trim() || !form.password) {
    ElMessage.warning("请输入账号和密码");
    return;
  }
  loading.value = true;
  try {
    await auth.login(form.account.trim(), form.password);
    const home = homeForRole(auth.user?.role);
    const redirect = typeof route.query.redirect === "string" ? route.query.redirect : home;
    await router.replace(redirect);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "登录失败");
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card" shadow="always">
      <div class="brand">
        <div class="brand-title">E 教千问</div>
        <div class="brand-sub">统一登录 · 系统将按你的角色进入对应工作台</div>
      </div>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="账号">
          <el-input
            v-model="form.account"
            placeholder="请输入学生 / 教师 / 管理员账号"
            autocomplete="username"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="请输入密码"
            autocomplete="current-password"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-button type="primary" class="submit" :loading="loading" @click="submit">
          登录
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background: linear-gradient(135deg, #111827, #1f2937 55%, #374151);
}
.login-card {
  width: 380px;
  padding: 8px 12px;
}
.brand {
  margin-bottom: 24px;
  text-align: center;
}
.brand-title {
  font-size: 20px;
  font-weight: 700;
  color: #111827;
}
.brand-sub {
  margin-top: 6px;
  color: #909399;
  font-size: 13px;
}
.submit {
  width: 100%;
  margin-top: 8px;
}
</style>
