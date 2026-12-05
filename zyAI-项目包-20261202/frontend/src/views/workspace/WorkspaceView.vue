<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ProductionRoute from "@/components/ProductionRoute.vue";
import TaskRow from "@/components/TaskRow.vue";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import { useAuthStore } from "@/stores/auth";
import type { Capabilities, WorkspaceSummary } from "@/types/api";

const router = useRouter();
const auth = useAuthStore();
const summary = ref<WorkspaceSummary | null>(null);
const capabilities = ref<Capabilities | null>(null);
const loading = ref(true);
const failed = ref(false);
const prompt = ref("");

async function load() {
  loading.value = true;
  failed.value = false;
  try {
    const [summaryResponse, capabilityResponse] = await Promise.all([
      api.get<WorkspaceSummary>("/workspace/summary"),
      api.get<Capabilities>("/system/capabilities"),
    ]);
    summary.value = summaryResponse.data;
    capabilities.value = capabilityResponse.data;
  } catch (error) {
    failed.value = true;
    showToast({ type: "fail", message: errorMessage(error, "工作台加载失败") });
  } finally {
    loading.value = false;
  }
}

function startTopic() {
  const target = {
    name: "topic-new",
    query: prompt.value.trim() ? { prompt: prompt.value.trim() } : undefined,
  };
  if (!auth.user?.role_ready) {
    router.push({
      name: "role-settings",
      query: {
        onboarding: "1",
        redirect: router.resolve(target).fullPath,
      },
    });
    return;
  }
  router.push(target);
}

onMounted(load);
</script>

<template>
  <main class="page workspace-page">
    <header class="workspace-header">
      <div>
        <p>先霆招生获客系统</p>
        <h1>您好，{{ auth.user?.nickname || "内容创作者" }}</h1>
      </div>
      <button type="button" aria-label="任务通知">
        <van-icon name="bell" />
      </button>
    </header>

    <van-skeleton v-if="loading" :row="6" class="workspace-skeleton" />

    <template v-else-if="!failed && summary">
      <section class="route-board surface" aria-labelledby="route-heading">
        <div class="route-board__heading">
          <div>
            <span>内容生产线</span>
            <h2 id="route-heading">从创作意图到确认文案</h2>
          </div>
          <small>{{ summary.is_first_use ? "待发车" : "运行中" }}</small>
        </div>
        <ProductionRoute :stages="summary.route_stages" />
      </section>

      <div
        v-if="capabilities?.llm.mode === 'demo'"
        class="mode-notice"
        role="status"
      >
        <van-icon name="warning-o" />
        <span>当前为本地 AI 演示模式；配置通义千问密钥后才会生成正式内容。</span>
      </div>

      <section v-if="summary.attention_tasks.length" class="task-section">
        <div class="section-heading">
          <h2 class="section-title">需要你处理</h2>
          <span>{{ summary.attention_tasks.length }} 项</span>
        </div>
        <div class="surface task-list">
          <TaskRow v-for="task in summary.attention_tasks" :key="task.id" :task="task" />
        </div>
      </section>

      <section v-else class="first-use surface">
        <ZyEmptyState
          title="还没有内容任务"
          description="输入一句创作意图，先霆招生获客系统会先给出 3–5 个可编辑选题。"
          action-label="开始第一个选题"
          icon="cluster-o"
          @action="startTopic"
        />
      </section>

      <section class="prompt-dock" aria-labelledby="prompt-title">
        <div>
          <span>开始一条内容线路</span>
          <h2 id="prompt-title">这条内容想讲什么？</h2>
        </div>
        <textarea
          v-model="prompt"
          rows="3"
          maxlength="2000"
          placeholder="例如：为想进入 AI 行业的大学生策划一条零基础就业指南"
          aria-label="输入创作意图"
        />
        <van-button type="primary" block round @click="startTopic">
          生成选题建议
        </van-button>
      </section>
    </template>

    <section v-else class="surface error-panel">
      <ZyEmptyState
        title="工作台暂时无法加载"
        description="请检查网络后重试，已有内容不会丢失。"
        action-label="重新加载"
        icon="warning-o"
        @action="load"
      />
    </section>
  </main>
</template>

<style scoped>
.workspace-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.workspace-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-top: env(safe-area-inset-top);
}

.workspace-header p {
  margin: 0 0 2px;
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 700;
}

.workspace-header h1 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 22px;
  line-height: 30px;
}

.workspace-header button {
  display: grid;
  width: 44px;
  height: 44px;
  border: 1px solid var(--zy-color-line);
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-surface);
  color: var(--zy-color-ink);
  font-size: 20px;
  place-items: center;
}

.route-board {
  padding: 16px 12px 14px;
}

.route-board__heading,
.section-heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.route-board__heading {
  padding: 0 4px 16px;
}

.route-board__heading span {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.route-board__heading h2 {
  margin: 2px 0 0;
  color: var(--zy-color-ink);
  font-size: 16px;
  line-height: 24px;
}

.route-board__heading small,
.section-heading span {
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 600;
}

.task-section {
  display: grid;
  gap: 10px;
}

.task-list {
  overflow: hidden;
}

.first-use {
  overflow: hidden;
}

.prompt-dock {
  padding: 16px;
  border-radius: var(--zy-radius-lg);
  background: var(--zy-color-ink);
  box-shadow: 0 8px 24px rgba(16, 38, 56, 0.14);
  color: #fff;
}

.prompt-dock span {
  color: #bad1d9;
  font-size: 12px;
}

.prompt-dock h2 {
  margin: 2px 0 12px;
  font-size: 17px;
  line-height: 24px;
}

.prompt-dock textarea {
  width: 100%;
  min-height: 92px;
  margin: 0 0 12px;
  padding: 12px;
  resize: vertical;
  border: 1px solid #496274;
  border-radius: var(--zy-radius-sm);
  outline: none;
  background: #183247;
  color: #fff;
  line-height: 21px;
}

.prompt-dock textarea::placeholder {
  color: #b6c6d0;
}

.prompt-dock textarea:focus {
  border-color: #7ed2ca;
  box-shadow: 0 0 0 2px rgba(126, 210, 202, 0.22);
}

.workspace-skeleton,
.error-panel {
  padding: 20px;
}
</style>
