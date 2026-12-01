<script setup lang="ts">
// 学生端外壳：移动端优先，桌面浏览器下居中收窄为手机宽度
</script>

<template>
  <div class="student-frame">
    <div class="student-app">
      <router-view />
    </div>
  </div>
</template>

<style scoped>
.student-frame {
  display: flex;
  justify-content: center;
  height: 100vh;
  background: #e9edf2;
}
.student-app {
  position: relative;
  width: 100%;
  max-width: 480px;
  height: 100vh;
  overflow-y: auto;
  background: #f7f8fa;
  /* 让内部 position: fixed 的吸底栏相对本容器定位 */
  transform: translateZ(0);
  box-shadow: 0 0 24px rgba(0, 0, 0, 0.08);
}
</style>
