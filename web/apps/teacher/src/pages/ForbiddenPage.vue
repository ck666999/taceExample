<script setup lang="ts">
import { useRouter } from "vue-router";

const router = useRouter();
</script>

<template>
  <div class="forbidden">
    <div class="code">403</div>
    <div class="text">当前账号没有访问该页面的权限</div>
    <el-button type="primary" @click="router.replace('/home')">返回工作台</el-button>
  </div>
</template>

<style scoped>
.forbidden {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
  gap: 12px;
}
.code {
  color: #111827;
  font-size: 56px;
  font-weight: 700;
}
.text {
  color: #909399;
  font-size: 14px;
}
</style>
