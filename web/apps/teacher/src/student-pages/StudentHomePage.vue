<script setup lang="ts">
import { api } from "@ejqw/api-client";
import type { MyExam } from "@ejqw/api-client";
import { showConfirmDialog, showToast } from "vant";
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

const router = useRouter();
const auth = useAuthStore();
const loading = ref(false);
const error = ref<string | null>(null);
const exams = ref<MyExam[]>([]);
const unread = ref(0);

const pending = computed(
  () => exams.value.filter((item) => !item.submitted && item.status !== "FINISHED" && item.status !== "GRADED").length,
);
const submitted = computed(() => exams.value.filter((item) => item.submitted).length);
const scored = computed(() => exams.value.filter((item) => item.total_score !== null).length);

/** 头像首字母占位：取姓名第一个字符，空则取"同" */
const avatarLetter = computed(() => (auth.user?.name || "同").charAt(0).toUpperCase());

const statusLabels: Record<string, string> = {
  CREATED: "未开始",
  ONGOING: "进行中",
  FINISHED: "已结束",
  GRADED: "已出分",
};

const statusTagType: Record<string, "warning" | "success" | "default" | "primary"> = {
  ONGOING: "warning",
  GRADED: "success",
  FINISHED: "default",
  CREATED: "primary",
};

onMounted(() => {
  void load();
});

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const [data, unreadData] = await Promise.all([
      api.exams.my({ page: 1, page_size: 100 }),
      auth.hasPermission("notice:read")
        ? api.notices.unreadCount()
        : Promise.resolve({ count: 0 }),
    ]);
    exams.value = data.list;
    unread.value = unreadData.count;
  } catch (e) {
    error.value = e instanceof Error ? e.message : "加载失败，请稍后重试";
    showToast(error.value);
  } finally {
    loading.value = false;
  }
}

function actionText(exam: MyExam): string {
  if (exam.submitted && exam.total_score !== null) return "查看成绩";
  if (exam.submitted) return "已交卷";
  if (exam.status === "ONGOING") return "去考试";
  if (exam.status === "FINISHED") return "已结束";
  return statusLabels[exam.status] ?? exam.status;
}

/** 按钮是否禁用：已提交 / 已结束 / 未到开始时间 */
function isActionDisabled(exam: MyExam): boolean {
  return Boolean(exam.submitted) || exam.status === "FINISHED" || exam.status === "CREATED";
}

function openExam(exam: MyExam): void {
  if (exam.submitted && exam.total_score !== null) {
    void router.push(`/s/exams/${exam.exam_id}/score`);
    return;
  }
  if (!exam.submitted && exam.status === "ONGOING") {
    void router.push(`/s/exams/${exam.exam_id}`);
  }
}

function pendingCount(): string {
  return pending.value > 0 ? `${pending.value} 场待完成` : "暂无待办";
}

async function logout(): Promise<void> {
  try {
    await showConfirmDialog({ title: "退出登录", message: "确定要退出当前账号吗？" });
  } catch {
    return;
  }
  auth.logout();
  await router.replace("/login");
}
</script>

<template>
  <div class="home">
    <!-- 顶部导航：移动端保留，PC 窄列模式隐藏（浏览器标签已说明页面） -->
    <van-nav-bar class="top-nav" title="首页">
      <template #right>
        <span class="nav-link" @click="logout">退出</span>
      </template>
    </van-nav-bar>

    <!-- ========== Hero 区：渐变头卡 + 头像 + 欢迎语 ========== -->
    <section class="hero">
      <div class="avatar" aria-hidden="true">{{ avatarLetter }}</div>
      <div class="hero-text">
        <div class="hello">你好，{{ auth.user?.name || "同学" }} 👋</div>
        <div class="sub">{{ pendingCount() }} · 已交卷 {{ submitted }} 场 · 已出分 {{ scored }} 场</div>
      </div>
      <!-- PC 端退出入口：与 avatar 同一视觉层，右侧靠右；移动端隐藏（有 van-nav-bar） -->
      <button class="hero-logout" type="button" @click="logout">
        <van-icon name="logout" />
        <span>退出</span>
      </button>
    </section>

    <!-- 骨架加载态 -->
    <template v-if="loading && !exams.length">
      <section class="section notice-section">
        <van-skeleton :row="1" :row-width="['100%']" :title="false" />
      </section>
      <section class="section">
        <div class="stats">
          <van-skeleton v-for="i in 3" :key="i" class="stat-skeleton" :row="2" :row-width="['60%', '40%']" :title="false" />
        </div>
      </section>
      <section class="section">
        <div class="actions">
          <van-skeleton class="action-skeleton" :row="2" :row-width="['50%', '80%']" :title="false" />
          <van-skeleton class="action-skeleton" :row="2" :row-width="['50%', '80%']" :title="false" />
        </div>
      </section>
    </template>

    <!-- 异常态：整页替换 -->
    <template v-else-if="error">
      <div class="section error-section">
        <van-empty image="error" :description="error">
          <van-button round type="primary" @click="load">重试</van-button>
        </van-empty>
      </div>
    </template>

    <!-- ========== 主内容（加载完成 / 有部分数据） ========== -->
    <template v-else>
      <!-- 通知公告（有权限才显示） -->
      <section v-if="auth.hasPermission('notice:read')" class="section notice-section" @click="router.push('/s/notices')">
        <div class="notice-entry">
          <div class="notice-left">
            <van-icon name="bell-o" class="notice-icon" />
            <span class="notice-title">通知公告</span>
          </div>
          <span class="notice-right">
            <template v-if="unread > 0">
              <van-badge :content="unread" />
              <van-icon name="arrow" class="notice-arrow" />
            </template>
            <template v-else>
              <span class="notice-muted">暂无未读</span>
            </template>
          </span>
        </div>
      </section>

      <!-- 统计三卡 -->
      <section class="section stats-section">
        <div class="stats">
          <div class="stat" @click="pending && router.push('/s/exams')">
            <div class="stat-top" />
            <div class="stat-value">{{ pending }}</div>
            <div class="stat-label">待考试</div>
          </div>
          <div class="stat" @click="submitted && router.push('/s/exams')">
            <div class="stat-top submitted" />
            <div class="stat-value">{{ submitted }}</div>
            <div class="stat-label">已交卷</div>
          </div>
          <div class="stat" @click="scored && router.push('/s/exams')">
            <div class="stat-top scored" />
            <div class="stat-value">{{ scored }}</div>
            <div class="stat-label">已出分</div>
          </div>
        </div>
      </section>

      <!-- 功能入口 -->
      <section class="section actions-section">
        <div class="actions">
          <div v-if="auth.hasPermission('exam:take')" class="action action-exam" @click="router.push('/s/exams')">
            <div class="action-icon" aria-hidden="true">
              <van-icon name="orders-o" />
            </div>
            <div class="action-title">我的考试</div>
            <div class="action-desc">参加考试与查看成绩</div>
            <van-icon name="arrow" class="action-arrow" />
          </div>
          <div v-if="auth.hasPermission('xoe:chat')" class="action action-xoe" @click="router.push('/s/xoe')">
            <div class="action-icon" aria-hidden="true">
              <van-icon name="service-o" />
            </div>
            <div class="action-title">智教小E</div>
            <div class="action-desc">不会的题随时问</div>
            <van-icon name="arrow" class="action-arrow" />
          </div>
        </div>
      </section>

      <!-- 近期考试 -->
      <section class="section list-section">
        <div class="section-head">
          <div class="section-title">近期考试</div>
          <van-button
            v-if="auth.hasPermission('exam:take') && exams.length > 5"
            link
            type="primary"
            size="small"
            @click="router.push('/s/exams')"
          >
            查看全部
          </van-button>
        </div>

        <!-- 空状态：van-empty + 引导按钮 -->
        <van-empty
          v-if="!exams.length"
          image="search"
          description="暂无考试安排"
          class="exam-empty"
        >
          <van-button v-if="auth.hasPermission('xoe:chat')" round type="primary" @click="router.push('/s/xoe')">
            先问问智教小E
          </van-button>
        </van-empty>

        <div
          v-for="exam in exams.slice(0, 5)"
          :key="exam.exam_id"
          class="exam"
          :class="{ 'is-disabled': isActionDisabled(exam) }"
        >
          <div class="exam-main" @click="openExam(exam)">
            <div class="exam-name">{{ exam.name }}</div>
            <div class="exam-meta">
              <van-tag
                :type="statusTagType[exam.status] ?? 'default'"
                plain
                round
              >
                {{ statusLabels[exam.status] ?? exam.status }}
              </van-tag>
              <span v-if="exam.total_score !== null" class="score">得分 {{ exam.total_score }}</span>
            </div>
          </div>
          <van-button
            size="small"
            :type="actionText(exam) === '去考试' ? 'primary' : 'default'"
            :disabled="isActionDisabled(exam)"
            round
            @click.stop="openExam(exam)"
          >
            {{ actionText(exam) }}
          </van-button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
/* ---------- 全局设计令牌（统一区块节奏） ---------- */
.home {
  --block-gap: 12px;
  --card-radius: 12px;
  --card-bg: #fff;
  --card-shadow: 0 1px 2px rgba(16, 24, 40, 0.04), 0 1px 3px rgba(16, 24, 40, 0.06);
  --card-shadow-hover: 0 4px 12px rgba(16, 24, 40, 0.08), 0 2px 4px rgba(16, 24, 40, 0.04);
  --brand: #1989fa;
  --brand-deep: #0f6ad8;
  --text-primary: #323233;
  --text-sub: #969799;
  --text-muted: #c8c9cc;
  --danger: #ee0a24;
  --success: #07c160;
  --warning: #ff976a;

  min-height: 100vh;
  background: #f7f8fa;
  padding-bottom: 32px;
}

/* 区块分组：统一上下外边距 */
.section {
  margin-top: var(--block-gap);
}

/* ---------- 顶部导航 ---------- */
.nav-link {
  color: var(--brand);
  font-size: 13px;
  font-weight: 500;
}
/* PC 窄列模式下隐藏 van-nav-bar（上方浏览器标签已说明页面） */
@media (min-width: 1024px) {
  .top-nav { display: none; }
}

/* ---------- Hero 区：名片式渐变头卡 ---------- */
.hero {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 12px 16px 0;
  padding: 20px 18px;
  border-radius: var(--card-radius);
  background: linear-gradient(135deg, #e8f3ff 0%, #fff 70%);
  box-shadow: var(--card-shadow);
}
.avatar {
  flex: none;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--brand) 0%, var(--brand-deep) 100%);
  color: #fff;
  font-size: 20px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 6px rgba(25, 137, 250, 0.28);
}
.hero-text { min-width: 0; flex: 1; }
.hello {
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.35;
}
.sub {
  margin-top: 6px;
  color: var(--text-sub);
  font-size: 13px;
  line-height: 1.5;
}
/* PC 端退出入口：默认隐藏，≥1024px 显示；挂在 hero 右侧，与头像/文本在同一行 */
.hero-logout {
  display: none;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  border: 1px solid rgba(16, 24, 40, 0.08);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.75);
  backdrop-filter: blur(4px);
  color: var(--text-sub);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  transition: background .16s ease, color .16s ease, border-color .16s ease;
}
.hero-logout:hover {
  background: rgba(255, 255, 255, 1);
  color: var(--danger);
  border-color: rgba(238, 10, 36, 0.22);
}
.hero-logout .van-icon { font-size: 14px; }

/* ---------- 通知公告 ---------- */
.notice-section { padding: 0 16px; }
.notice-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  border-radius: var(--card-radius);
  background: var(--card-bg);
  box-shadow: var(--card-shadow);
  cursor: pointer;
  transition: box-shadow .16s ease, transform .16s ease;
}
.notice-entry:hover {
  box-shadow: var(--card-shadow-hover);
  transform: translateY(-1px);
}
.notice-left {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-primary);
  font-size: 15px;
  font-weight: 600;
}
.notice-icon { color: var(--brand); font-size: 16px; }
.notice-right {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-muted);
}
.notice-arrow { color: var(--text-muted); font-size: 12px; }
.notice-muted { color: var(--text-muted); font-size: 12px; }

/* ---------- 统计三卡 ---------- */
.stats-section { padding: 0 16px; }
.stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.stat {
  position: relative;
  padding: 16px 8px;
  border-radius: var(--card-radius);
  background: var(--card-bg);
  text-align: center;
  box-shadow: var(--card-shadow);
  transition: box-shadow .16s ease, transform .16s ease;
}
.stat:hover { box-shadow: var(--card-shadow-hover); }
.stat[onclick] { cursor: pointer; }
.stat[onclick]:hover { transform: translateY(-1px); }
/* 顶部彩色细线：区分语义 */
.stat-top {
  position: absolute;
  top: 0;
  left: 12px;
  right: 12px;
  height: 3px;
  border-radius: 3px 3px 0 0;
  background: var(--brand);
}
.stat-top.submitted { background: var(--brand-deep); }
.stat-top.scored { background: var(--success); }
.stat-value {
  color: var(--brand);
  font-size: 24px;
  font-weight: 700;
  line-height: 1.1;
  margin-top: 4px;
}
.stat-label {
  margin-top: 6px;
  color: var(--text-sub);
  font-size: 12px;
}

/* ---------- 功能入口 ---------- */
.actions-section { padding: 0 16px; }
.actions {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.action {
  position: relative;
  padding: 18px 16px 16px;
  border-radius: var(--card-radius);
  background: linear-gradient(135deg, #eef5ff, #ffffff);
  box-shadow: var(--card-shadow);
  cursor: pointer;
  transition: box-shadow .16s ease, transform .16s ease;
}
.action:hover {
  box-shadow: var(--card-shadow-hover);
  transform: translateY(-1px);
}
.action-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: rgba(25, 137, 250, 0.12);
  color: var(--brand);
  font-size: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 10px;
}
.action-xoe .action-icon { background: rgba(127, 90, 240, 0.14); color: #7f5af0; }
.action-title {
  color: var(--text-primary);
  font-size: 16px;
  font-weight: 600;
}
.action-desc {
  margin-top: 4px;
  color: var(--text-sub);
  font-size: 12px;
}
.action-arrow {
  position: absolute;
  top: 18px;
  right: 14px;
  color: var(--text-muted);
  font-size: 12px;
}

/* ---------- 近期考试 ---------- */
.list-section { padding: 0 16px 0; }
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 2px 8px;
}
.section-title {
  color: var(--text-primary);
  font-size: 15px;
  font-weight: 600;
}
.exam {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
  padding: 14px 14px 14px 16px;
  border-radius: var(--card-radius);
  background: var(--card-bg);
  box-shadow: var(--card-shadow);
  transition: box-shadow .16s ease, transform .16s ease;
}
.exam:hover { box-shadow: var(--card-shadow-hover); }
.exam.is-disabled { opacity: .85; }
.exam-main { flex: 1; min-width: 0; cursor: pointer; }
.exam-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
}
.exam-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  flex-wrap: wrap;
}
.score {
  color: var(--danger);
  font-size: 12px;
  font-weight: 600;
}
.exam-empty {
  padding: 16px 0 8px;
}
.exam-empty :deep(.van-empty__description) {
  font-size: 13px;
  color: var(--text-sub);
}

/* ---------- 骨架加载态 ---------- */
.notice-section { padding: 0 16px; }
.stat-skeleton, .action-skeleton {
  padding: 14px 12px;
  border-radius: var(--card-radius);
  background: var(--card-bg);
  box-shadow: var(--card-shadow);
}

/* ---------- 异常态 ---------- */
.error-section { padding: 32px 16px; }

/* ---------- 响应式：PC 窄列（≥1024px） ---------- */
@media (min-width: 1024px) {
  .home { --block-gap: 16px; }
  /* PC 隐藏 van-nav-bar，用 Hero 内的退出按钮替代 */
  .top-nav { display: none; }
  .hero-logout { display: inline-flex; }
  .hero { margin: 20px 16px 0; padding: 24px 22px; }
  .avatar { width: 48px; height: 48px; font-size: 22px; }
  .hello { font-size: 22px; }
  .sub { font-size: 14px; }
  .stats { gap: 14px; }
  .stat { padding: 20px 8px; }
  .stat-value { font-size: 26px; }
  .stat-label { font-size: 13px; }
  .actions { gap: 14px; }
  .action { padding: 20px 18px 18px; }
  .action-icon { width: 40px; height: 40px; font-size: 22px; margin-bottom: 12px; }
  .action-title { font-size: 17px; }
  .action-desc { font-size: 13px; }
}

/* ---------- 小屏（<360px）：压缩节奏 ---------- */
@media (max-width: 359px) {
  .home { --block-gap: 10px; }
  .hero { padding: 16px 14px; margin: 8px 12px 0; gap: 10px; }
  .avatar { width: 40px; height: 40px; font-size: 18px; }
  .hello { font-size: 18px; }
  .stats { gap: 8px; }
  .stat-value { font-size: 20px; }
  .actions { gap: 8px; }
  .exam { padding: 12px; }
}
</style>
