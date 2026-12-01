<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

interface MenuItem {
  path: string;
  title: string;
  order: number;
  /** Element Plus 图标组件名，例如 "EditPen" */
  icon?: string;
}

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

/**
 * path → Element Plus 图标组件名映射表。
 * 不改 router meta（保持现有 menu/order/permission 字段不变），
 * 避免大范围路由元数据调整。图标名来自 @element-plus/icons-vue。
 */
const ICON_MAP: Record<string, string> = {
  "/home": "Monitor",
  "/questions": "Collection",
  "/questions/new": "EditPen",
  "/questions/generate": "MagicStick",
  "/questions/import": "Upload",
  "/knowledge-points": "CollectionTag",
  "/papers": "Document",
  "/exams": "Reading",
  "/xoe": "ChatDotRound",
  "/feedback": "ChatLineSquare",
  "/tasks": "Tools",
  "/files": "FolderOpened",
  "/notices": "Bell",
  "/users": "User",
  "/metrics": "DataAnalysis",
};

const roleLabels: Record<string, string> = {
  ADMIN: "管理员",
  TEACHER: "教师",
};

/** 侧边栏折叠状态：false=208px 展开，true=64px 折叠 */
const collapsed = ref(false);

const menuItems = computed<MenuItem[]>(() =>
  router
    .getRoutes()
    .filter((record) => record.meta.menu && record.meta.title)
    .filter((record) => !record.meta.permission || auth.hasPermission(record.meta.permission))
    .map((record) => ({
      path: record.path,
      title: record.meta.title as string,
      order: record.meta.order ?? 999,
      icon: ICON_MAP[record.path],
    }))
    .sort((a, b) => a.order - b.order),
);

function roleLabel(): string {
  return roleLabels[auth.user?.role ?? ""] ?? auth.user?.role ?? "";
}

const workspaceTitle = computed(() =>
  auth.user?.role === "ADMIN" ? "管理工作台" : "教师工作台",
);

/** 头像首字母（取姓名第一个字符，大写） */
const avatarLetter = computed(
  () => (auth.user?.name || "U").charAt(0).toUpperCase(),
);

async function logout(): Promise<void> {
  auth.logout();
  await router.replace("/login");
}

function toggleCollapse(): void {
  collapsed.value = !collapsed.value;
}
</script>

<template>
  <el-container class="layout">
    <!-- ========== 侧栏 ========== -->
    <el-aside
      :width="collapsed ? '64px' : '208px'"
      class="aside"
      :class="{ 'is-collapsed': collapsed }"
    >
      <!-- 品牌区 + 折叠按钮 -->
      <div class="brand">
        <div class="brand-inner">
          <el-icon class="brand-icon"><Monitor /></el-icon>
          <span v-show="!collapsed" class="brand-title">E 教千问</span>
        </div>
        <el-tooltip
          :content="collapsed ? '展开菜单' : '收起菜单'"
          placement="right"
          :show-after="150"
        >
        <el-button
            link
            class="collapse-btn"
            aria-label="切换侧栏"
            @click="toggleCollapse"
          >
            <el-icon>
              <component :is="collapsed ? 'Expand' : 'Fold'" />
            </el-icon>
          </el-button>
        </el-tooltip>
      </div>

      <!-- 菜单项：icon 放默认 slot（Element Plus 自动识别并加样式），文字放 #title；
           激活指示条绝对定位覆盖在最左侧，脱离文档流 -->
      <el-menu
        :default-active="route.path"
        router
        class="menu"
        :collapse="collapsed"
        :collapse-transition="false"
        unique-opened
      >
        <el-menu-item
          v-for="item in menuItems"
          :key="item.path"
          :index="item.path"
          class="menu-item"
        >
          <!-- 默认 slot 放 el-icon（Element Plus 2.x 官方用法，自动对齐、自动缩放进折叠态） -->
          <el-icon v-if="item.icon">
            <component :is="item.icon" />
          </el-icon>
          <template #title>
            <span class="menu-label">{{ item.title }}</span>
          </template>
          <!-- 激活项左侧 3px 品牌蓝指示条：绝对定位脱离文档流，对所有项渲染，非激活时 opacity:0 -->
          <span class="active-indicator" aria-hidden="true" />
        </el-menu-item>
      </el-menu>
    </el-aside>

    <!-- ========== 主内容 ========== -->
    <el-container>
      <el-header class="header">
        <div class="header-left">
          <span class="title">{{ workspaceTitle }}</span>
          <el-tag v-if="roleLabel()" size="small" type="info" effect="plain" round>
            {{ roleLabel() }}
          </el-tag>
        </div>
        <div class="account">
          <!-- 圆形头像（取姓名首字母 + 品牌蓝渐变） -->
          <div class="user-avatar" aria-hidden="true">{{ avatarLetter }}</div>
          <span class="name">{{ auth.user?.name || "未登录" }}</span>
          <el-divider direction="vertical" class="account-divider" />
          <el-button link class="logout-link" @click="logout">
            <el-icon><SwitchButton /></el-icon>
            退出登录
          </el-button>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
/* ---------- 设计令牌：注册在组件根元素 .aside 上 ----------
   scoped 里的 :root 会被编译成 [data-v-xxx]:root（无效），
   必须挂在有 data-v 属性的元素上，var() 才能解析 */
.aside {
  /* ============ 侧栏：深海军蓝系 ============
     不是纯白、不是纯黑，是带彩感的暗色底；
     激活态用品牌蓝实心块，点击后立刻能看出来 */
  --aside-bg: #1e2a3a;                   /* 侧栏底色：深海军蓝 */
  --aside-bg-collapsed: #17202d;         /* 折叠时更深一点 */
  --aside-item: #c9d3e3;                 /* 普通菜单项文字色：浅蓝灰 */
  --aside-item-hover: #ffffff;           /* hover/激活文字色 */
  --aside-hover-bg: rgba(64, 158, 255, 0.18);  /* hover 半透明蓝 */
  --aside-active-bg: #409eff;            /* 激活态：品牌蓝实心底（最明显） */
  --aside-active-indicator: #79bbff;     /* 激活指示条：更亮的蓝，叠在实心蓝上仍有层次 */
  --aside-border: rgba(255, 255, 255, 0.08);
  --brand-blue: #409eff;
}

/* ---------- 侧栏 ---------- */
.aside {
  position: relative;
  background: var(--aside-bg);
  color: var(--aside-item);
  transition: width .2s cubic-bezier(.4, 0, .2, 1);
  overflow-x: hidden;
  overflow-y: auto;
}
.aside::-webkit-scrollbar { width: 4px; }
.aside::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.08); border-radius: 4px; }
.aside::-webkit-scrollbar-thumb:hover { background: rgba(255, 255, 255, 0.16); }

/* 折叠态底色更深一点 */
.aside.is-collapsed { background: var(--aside-bg-collapsed); }

/* ---------- 品牌区 ---------- */
.brand {
  position: relative;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px 0 16px;
  border-bottom: 1px solid var(--aside-border);
  user-select: none;
}
.brand-inner {
  display: flex;
  align-items: center;
  gap: 10px;
  overflow: hidden;
}
.brand-icon {
  flex: none;
  width: 28px;
  height: 28px;
  border-radius: 7px;
  background: linear-gradient(135deg, var(--brand-blue), #2b7de9);
  color: #fff;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 6px rgba(64, 158, 255, 0.3);
}
.brand-title {
  font-weight: 600;
  font-size: 15px;
  letter-spacing: 0.5px;
  color: #fff;
  white-space: nowrap;
}
.aside.is-collapsed .brand-inner { width: 32px; }

/* 折叠按钮 */
.collapse-btn {
  flex: none;
  color: var(--aside-item);
  font-size: 16px;
  padding: 6px;
}
.collapse-btn:hover { color: #fff; }

/* ---------- 菜单 ---------- */
.menu {
  border-right: none;
  background: transparent;
  padding: 8px 8px 16px;
}
.menu :deep(.el-menu-item) {
  position: relative;
  height: 40px;
  margin-bottom: 2px;
  border-radius: 6px;
  padding: 0 12px 0 16px;
  color: var(--aside-item);
  transition: background-color .18s ease, color .18s ease;
}
.menu :deep(.el-menu-item:hover) {
  background: var(--aside-hover-bg);
  color: var(--aside-item-hover);
}
.menu :deep(.el-menu-item .el-menu-item__title) {
  flex: none;
  font-size: 14px;
  font-weight: 400;
}

/* 折叠态底色更深一点 */
.aside.is-collapsed { background: var(--aside-bg-2); }

/* 折叠态：缩小 padding、无圆角 */
.aside.is-collapsed .menu :deep(.el-menu-item) {
  padding: 0;
  justify-content: center;
  border-radius: 8px;
}

/* 覆盖 Element Plus 默认 slot 里 icon 的 margin：默认 10px 改成 12px，左侧对齐更顺 */
.menu :deep(.el-menu-item > .el-icon:first-child) {
  margin-right: 12px;
  font-size: 16px;
}
.aside.is-collapsed .menu :deep(.el-menu-item > .el-icon:first-child) {
  margin-right: 0;
}
.menu :deep(.el-menu-item.is-active) {
  background: var(--aside-active-bg);
  color: #fff;
  font-weight: 500;
}
/* 激活项左侧 3px 品牌蓝指示条 */
.active-indicator {
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: 0 2px 2px 0;
  background: var(--aside-active-indicator);
  opacity: 0;
  transition: opacity .18s ease;
}
.menu :deep(.el-menu-item.is-active) .active-indicator {
  opacity: 1;
}

/* ---------- 顶栏 ---------- */
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #e5e7eb;
  background: #fff;
  padding: 0 24px;
  height: 56px;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}
.title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.account {
  display: flex;
  align-items: center;
  gap: 10px;
}
.user-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--brand-blue), #2b7de9);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 1px 3px rgba(64, 158, 255, 0.28);
  flex: none;
}
.name {
  color: #303133;
  font-size: 14px;
}
.account-divider { height: 18px; }
.logout-link {
  color: #909399;
  font-size: 13px;
  padding: 0 4px;
}
.logout-link:hover { color: var(--brand-blue); }

/* ---------- 主内容 ---------- */
.main {
  background: #f5f7fa;
  padding: 20px;
}

/* ---------- 响应式 ---------- */
@media (max-width: 1024px) {
  .aside { width: 64px !important; } /* 平板以下强制折叠 */
  .header { padding: 0 16px; }
}
</style>
