<script setup lang="ts">
import { useRouter } from "vue-router";

const router = useRouter();
</script>

<template>
  <div class="forbidden">
    <div class="code">403</div>
    <div class="text">当前账号没有访问该页面的权限</div>
    <van-button type="primary" round @click="router.replace('/s/home')">返回首页</van-button>
  </div>
</template>

<style scoped>
.forbidden {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 80vh;
  gap: 12px;
}
.code {
  color: #323233;
  font-size: 56px;
  font-weight: 700;
}
.text {
  color: #969799;
  font-size: 14px;
}
</style>
