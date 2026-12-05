import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";
import { getAccessToken } from "@/api/client";

const routes: RouteRecordRaw[] = [
  {
    path: "/auth/login",
    name: "login",
    component: () => import("@/views/auth/LoginView.vue"),
    meta: { guest: true, title: "登录" },
  },
  {
    path: "/auth/register",
    name: "register",
    component: () => import("@/views/auth/RegisterView.vue"),
    meta: { guest: true, title: "注册" },
  },
  {
    path: "/reset-password",
    name: "reset-password",
    component: () => import("@/views/auth/ResetPasswordView.vue"),
    meta: { guest: true, allowAuthenticated: true, title: "重置密码" },
  },
  {
    path: "/",
    component: () => import("@/layouts/AppShell.vue"),
    meta: { requiresAuth: true },
    children: [
      {
        path: "",
        redirect: "/workspace",
      },
      {
        path: "workspace",
        name: "workspace",
        component: () => import("@/views/workspace/WorkspaceView.vue"),
        meta: { title: "工作台", tab: "workspace" },
      },
      {
        path: "content",
        name: "content",
        component: () => import("@/views/content/ContentLibraryView.vue"),
        meta: { title: "内容库", tab: "content" },
      },
      {
        path: "interaction",
        name: "interaction",
        component: () => import("@/views/interaction/InteractionView.vue"),
        meta: { title: "互动", tab: "interaction" },
      },
      {
        path: "profile",
        name: "profile",
        component: () => import("@/views/profile/ProfileView.vue"),
        meta: { title: "我的", tab: "profile" },
      },
    ],
  },
  {
    path: "/content/matrix-daily/create",
    name: "matrix-daily-create",
    component: () => import("@/views/content/MatrixDailyCreateView.vue"),
    meta: { requiresAuth: true, requiresPersona: true, title: "创建矩阵日更任务" },
  },
  {
    path: "/content/matrix-daily/tasks/:id",
    name: "matrix-daily-task",
    component: () => import("@/views/content/MatrixDailyTaskView.vue"),
    meta: { requiresAuth: true, requiresPersona: true, title: "矩阵日更任务" },
  },
  {
    path: "/content/topics/new",
    name: "topic-new",
    component: () => import("@/views/content/TopicCreateView.vue"),
    meta: { requiresAuth: true, requiresPersona: true, title: "创建选题" },
  },
  {
    path: "/content/topics/:id/chat",
    name: "topic-chat",
    component: () => import("@/views/content/TopicChatView.vue"),
    meta: { requiresAuth: true, requiresPersona: true, title: "文案生成" },
  },
  {
    path: "/content/scripts/:id/edit",
    name: "script-edit",
    component: () => import("@/views/content/ScriptEditorView.vue"),
    meta: { requiresAuth: true, requiresPersona: true, title: "文案编辑" },
  },
  {
    path: "/interaction/messages/:accountId/:userId",
    name: "message-conversation",
    component: () => import("@/views/interaction/MessageConversationView.vue"),
    meta: { requiresAuth: true, title: "私信会话" },
  },
  {
    path: "/profile/role",
    name: "role-settings",
    component: () => import("@/views/profile/RoleSettingsView.vue"),
    meta: { requiresAuth: true, title: "我的创作角色" },
  },
  {
    path: "/profile/security",
    name: "profile-security",
    component: () => import("@/views/profile/SecuritySettingsView.vue"),
    meta: { requiresAuth: true, title: "登录与安全" },
  },
  {
    path: "/admin/applications",
    name: "admin-applications",
    component: () => import("@/views/admin/AdminApplicationsView.vue"),
    meta: { requiresAuth: true, requiresAdmin: true, title: "注册账号管理" },
  },
  {
    path: "/admin/knowledge-bases",
    name: "admin-knowledge-bases",
    component: () => import("@/views/admin/AdminKnowledgeBasesView.vue"),
    meta: { requiresAuth: true, requiresAdmin: true, title: "管理员知识库" },
  },
  {
    path: "/admin/models",
    name: "admin-models",
    component: () => import("@/views/admin/AdminModelsView.vue"),
    meta: { requiresAuth: true, requiresAdmin: true, title: "模型管理" },
  },
  {
    path: "/admin/system-parameters",
    name: "admin-system-parameters",
    component: () => import("@/views/admin/AdminSystemParametersView.vue"),
    meta: { requiresAuth: true, requiresAdmin: true, title: "系统参数配置" },
  },
  {
    path: "/admin/compliance",
    name: "admin-compliance",
    component: () => import("@/views/admin/AdminComplianceView.vue"),
    meta: { requiresAuth: true, requiresAdmin: true, title: "合规内容配置" },
  },
  {
    path: "/profile/dashboard",
    name: "dashboard",
    component: () => import("@/views/profile/DashboardView.vue"),
    meta: { requiresAuth: true, title: "数据看板" },
  },
  {
    path: "/profile/accounts",
    name: "accounts",
    component: () => import("@/views/profile/AccountsView.vue"),
    meta: { requiresAuth: true, title: "平台账号" },
  },
  {
    path: "/profile/knowledge-bases",
    name: "knowledge-bases",
    component: () => import("@/views/profile/KnowledgeBasesView.vue"),
    meta: { requiresAuth: true, title: "我的知识库" },
  },
  {
    path: "/profile/knowledge-bases/:id",
    name: "knowledge-base-detail",
    component: () => import("@/views/profile/KnowledgeBaseDetailView.vue"),
    meta: { requiresAuth: true, title: "知识库详情" },
  },
  {
    path: "/product",
    name: "product",
    component: () => import("@/views/ProductView.vue"),
    meta: { title: "先霆招生获客系统" },
  },
  {
    path: "/legal/:type(terms|privacy)",
    name: "legal",
    component: () => import("@/views/LegalView.vue"),
    meta: { title: "协议与隐私" },
  },
  {
    path: "/:pathMatch(.*)*",
    component: () => import("@/views/NotFoundView.vue"),
    meta: { title: "页面不存在" },
  },
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior: () => ({ top: 0 }),
});

router.beforeEach(async (to) => {
  document.title = `${String(to.meta.title || "先霆招生获客系统")} · 先霆招生获客系统`;
  if (to.meta.requiresAuth) {
    const { useAuthStore } = await import("@/stores/auth");
    const auth = useAuthStore();
    await auth.restore();
    if (!auth.isAuthenticated) {
      return { name: "login", query: { redirect: to.fullPath } };
    }
    if (to.meta.requiresAdmin && !auth.user?.is_admin) return { name: "workspace" };
    if (to.meta.requiresPersona && !auth.user?.role_ready) {
      return {
        name: "role-settings",
        query: { onboarding: "1", redirect: to.fullPath },
      };
    }
  }
  if (to.meta.guest && getAccessToken() && !to.meta.allowAuthenticated) {
    return { name: "workspace" };
  }
});

export default router;
