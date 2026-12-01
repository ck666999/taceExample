import { createRouter, createWebHistory } from "vue-router";

import TeacherLayout from "../layouts/TeacherLayout.vue";
import { useAuthStore } from "../stores/auth";

declare module "vue-router" {
  interface RouteMeta {
    title?: string;
    /** 公开页面：无需登录 */
    public?: boolean;
    /** 访问该页面需要的权限码，与后端 /auth/me 返回的 permissions 对应 */
    permission?: string;
    /** 是否进入教师侧边菜单 */
    menu?: boolean;
    /** 菜单排序 */
    order?: number;
  }
}

export function homeForRole(role: string | undefined): string {
  return role === "STUDENT" ? "/s/home" : "/home";
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: "/login",
      name: "login",
      meta: { public: true, title: "登录" },
      component: () => import("../pages/LoginPage.vue"),
    },
    {
      path: "/403",
      name: "forbidden",
      meta: { title: "无权限" },
      component: () => import("../pages/ForbiddenPage.vue"),
    },

    // ========== 教师端 / 管理端 ==========
    {
      path: "/",
      component: TeacherLayout,
      children: [
        { path: "", redirect: "/home" },
        {
          path: "home",
          name: "dashboard",
          meta: { title: "工作台", menu: true, order: 1 },
          component: () => import("../pages/DashboardPage.vue"),
        },
        {
          path: "questions",
          name: "question-list",
          meta: { title: "题库管理", menu: true, order: 2, permission: "question:read" },
          component: () => import("../pages/QuestionListPage.vue"),
        },
        {
          path: "questions/new",
          name: "question-new",
          meta: { title: "新建题目", menu: true, order: 3, permission: "question:write" },
          component: () => import("../pages/QuestionEditPage.vue"),
        },
        {
          path: "questions/generate",
          name: "question-generate",
          meta: { title: "AI 出题", menu: true, order: 4, permission: "question:generate" },
          component: () => import("../pages/QuestionGeneratePage.vue"),
        },
        {
          path: "questions/import",
          name: "question-import",
          meta: { title: "批量导入", menu: true, order: 5, permission: "question:write" },
          component: () => import("../pages/QuestionImportPage.vue"),
        },
        {
          path: "questions/:id(\\d+)",
          name: "question-detail",
          meta: { title: "题目详情", permission: "question:read" },
          component: () => import("../pages/QuestionDetailPage.vue"),
        },
        {
          path: "questions/:id(\\d+)/edit",
          name: "question-edit",
          meta: { title: "编辑题目", permission: "question:write" },
          component: () => import("../pages/QuestionEditPage.vue"),
        },
        {
          path: "knowledge-points",
          name: "knowledge-points",
          meta: { title: "知识点", menu: true, order: 6, permission: "kp:read" },
          component: () => import("../pages/KnowledgePointPage.vue"),
        },
        {
          path: "papers",
          name: "paper-list",
          meta: { title: "试卷管理", menu: true, order: 7, permission: "paper:read" },
          component: () => import("../pages/PaperListPage.vue"),
        },
        {
          path: "papers/:id(\\d+)/edit",
          name: "paper-edit",
          meta: { title: "编辑试卷", permission: "paper:write" },
          component: () => import("../pages/PaperEditPage.vue"),
        },
        {
          path: "exams",
          name: "exam-list",
          meta: { title: "考试管理", menu: true, order: 8, permission: "exam:read" },
          component: () => import("../pages/ExamListPage.vue"),
        },
        {
          path: "exams/:id(\\d+)/review",
          name: "exam-review",
          meta: { title: "复核队列", permission: "grading:review" },
          component: () => import("../pages/ReviewQueuePage.vue"),
        },
        {
          path: "exams/:id(\\d+)/report",
          name: "exam-report",
          meta: { title: "成绩报告", permission: "report:read" },
          component: () => import("../pages/ReportPage.vue"),
        },
        {
          path: "xoe",
          name: "xoe-chat",
          meta: { title: "智教小E", menu: true, order: 9, permission: "xoe:chat" },
          component: () => import("../pages/XoeChatPage.vue"),
        },
        {
          path: "xoe/feedback",
          name: "xoe-feedback",
          meta: { title: "反馈处理", menu: true, order: 10, permission: "xoe:feedback" },
          component: () => import("../pages/FeedbackQueuePage.vue"),
        },
        {
          path: "tasks",
          name: "task-center",
          meta: { title: "任务中心", menu: true, order: 11, permission: "task:read" },
          component: () => import("../pages/TaskCenterPage.vue"),
        },
        {
          path: "files",
          name: "file-center",
          meta: { title: "文件中心", menu: true, order: 12, permission: "file:read" },
          component: () => import("../pages/FileCenterPage.vue"),
        },
        {
          path: "notices",
          name: "notice-admin",
          meta: { title: "通知公告", menu: true, order: 13, permission: "notice:read" },
          component: () => import("../pages/NoticeAdminPage.vue"),
        },
        {
          path: "users",
          name: "user-admin",
          meta: { title: "用户管理", menu: true, order: 14, permission: "admin:user" },
          component: () => import("../pages/UserAdminPage.vue"),
        },
        {
          path: "metrics",
          name: "metrics",
          meta: { title: "指标总览", menu: true, order: 15, permission: "admin:metrics" },
          component: () => import("../pages/MetricsPage.vue"),
        },
      ],
    },

    // ========== 学生端（StudentLayout，Vant 移动端风格） ==========
    {
      path: "/s",
      component: () => import("../layouts/StudentLayout.vue"),
      children: [
        { path: "", redirect: "/s/home" },
        {
          path: "home",
          name: "student-home",
          meta: { title: "首页" },
          component: () => import("../student-pages/StudentHomePage.vue"),
        },
        {
          path: "notices",
          name: "student-notices",
          meta: { title: "通知公告", permission: "notice:read" },
          component: () => import("../student-pages/NoticesPage.vue"),
        },
        {
          path: "exams",
          name: "student-exams",
          meta: { title: "我的考试", permission: "exam:take" },
          component: () => import("../student-pages/MyExamsPage.vue"),
        },
        {
          path: "exams/:id(\\d+)/score",
          name: "student-score",
          meta: { title: "成绩详情", permission: "score:self" },
          component: () => import("../student-pages/ScoreDetailPage.vue"),
        },
        {
          path: "exams/:id(\\d+)",
          name: "student-answer",
          meta: { title: "在线答题", permission: "exam:take" },
          component: () => import("../student-pages/ExamAnswerPage.vue"),
        },
        {
          path: "xoe",
          name: "student-xoe",
          meta: { title: "智教小E", permission: "xoe:chat" },
          component: () => import("../student-pages/XoeChatPage.vue"),
        },
      ],
    },
  ],
});

/** 判断路径是否属于学生端命名空间 */
function isStudentPath(path: string): boolean {
  return path.startsWith("/s/") || path === "/s";
}

router.beforeEach(async (to) => {
  const auth = useAuthStore();

  // 1. 公开页面：登录页
  if (to.meta.public) {
    if (!auth.isAuthenticated) return true;
    const user = await auth.loadUser();
    if (!user) return true;
    return homeForRole(user.role);
  }

  // 2. 未登录 → 跳登录
  if (!auth.isAuthenticated) {
    return { path: "/login", query: { redirect: to.fullPath } };
  }

  // 3. 加载 / 刷新用户信息
  const user = await auth.loadUser();
  if (!user) return { path: "/login", query: { redirect: to.fullPath } };

  // 4. 角色守卫：STUDENT 只能访问 /s/**，ADMIN/TEACHER 不能访问 /s/**
  const onStudentSide = isStudentPath(to.path);
  if (user.role === "STUDENT" && !onStudentSide && to.path !== "/403") {
    return "/s/home";
  }
  if (user.role !== "STUDENT" && onStudentSide) {
    return "/home";
  }

  // 5. 权限码校验
  if (to.meta.permission && !auth.hasPermission(to.meta.permission)) {
    return "/403";
  }

  return true;
});

export default router;
