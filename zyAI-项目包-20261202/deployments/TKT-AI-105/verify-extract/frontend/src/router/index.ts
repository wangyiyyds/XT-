import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";
import { api, getAccessToken, setAccessToken } from "@/api/client";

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
        meta: { title: "内容", tab: "content" },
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
    meta: { requiresAuth: true, title: "创建矩阵日更任务" },
  },
  {
    path: "/content/matrix-daily/tasks/:id",
    name: "matrix-daily-task",
    component: () => import("@/views/content/MatrixDailyTaskView.vue"),
    meta: { requiresAuth: true, title: "矩阵日更任务" },
  },
  {
    path: "/content/topics/new",
    name: "topic-new",
    component: () => import("@/views/content/TopicCreateView.vue"),
    meta: { requiresAuth: true, title: "创建选题" },
  },
  {
    path: "/content/topics/:id/chat",
    name: "topic-chat",
    component: () => import("@/views/content/TopicChatView.vue"),
    meta: { requiresAuth: true, title: "文案生成" },
  },
  {
    path: "/content/scripts/:id/edit",
    name: "script-edit",
    component: () => import("@/views/content/ScriptEditorView.vue"),
    meta: { requiresAuth: true, title: "方案编辑" },
  },
  {
    path: "/content/scripts/:id/video",
    name: "video-create",
    component: () => import("@/views/content/VideoCreateView.vue"),
    meta: { requiresAuth: true, title: "生成视频" },
  },
  {
    path: "/content/videos/:id",
    name: "video-task",
    component: () => import("@/views/content/VideoTaskView.vue"),
    meta: { requiresAuth: true, title: "视频任务" },
  },
  {
    path: "/content/videos/:id/publish",
    name: "video-publish",
    component: () => import("@/views/content/PublishView.vue"),
    meta: { requiresAuth: true, title: "平台分发" },
  },
  {
    path: "/interaction/messages/:accountId/:userId",
    name: "message-conversation",
    component: () => import("@/views/interaction/MessageConversationView.vue"),
    meta: { requiresAuth: true, title: "私信会话" },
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
    meta: { title: "智营AI 内容营销平台" },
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

let refreshAttempted = false;

async function restoreAccessToken(): Promise<boolean> {
  if (getAccessToken()) return true;
  if (refreshAttempted) return false;

  refreshAttempted = true;
  try {
    const response = await api.post<{ access_token: string }>("/auth/refresh");
    setAccessToken(response.data.access_token);
    return true;
  } catch {
    setAccessToken(null);
    return false;
  }
}

router.beforeEach(async (to) => {
  document.title = `${String(to.meta.title || "智营AI")} · 智营AI`;
  const hasToken =
    Boolean(getAccessToken()) ||
    ((to.meta.requiresAuth || to.meta.guest) && (await restoreAccessToken()));
  if (to.meta.requiresAuth && !hasToken) {
    return { name: "login", query: { redirect: to.fullPath } };
  }
  if (to.meta.guest && hasToken) {
    return { name: "workspace" };
  }
});

export default router;
