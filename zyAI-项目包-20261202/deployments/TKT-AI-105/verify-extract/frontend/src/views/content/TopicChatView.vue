<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import { postSse, type SseEvent } from "@/api/sse";
import ProductionRoute from "@/components/ProductionRoute.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  ChatMessage,
  Conversation,
  KnowledgeUsage,
  RouteStage,
  ScriptPlan,
  Topic,
} from "@/types/api";

const route = useRoute();
const router = useRouter();
const topicId = Number(route.params.id);
const topic = ref<Topic | null>(null);
const conversationId = ref<number | null>(null);
const messages = ref<ChatMessage[]>([]);
const input = ref("");
const loading = ref(false);
const initialLoading = ref(true);
const interrupted = ref(false);
const providerMode = ref<"mock" | "live" | null>(null);
const generatedPlan = ref<ScriptPlan | null>(null);
const generatedScriptId = ref<number | null>(null);
const knowledgeUsage = ref<KnowledgeUsage | null>(null);
const referenceIsCurrent = ref(false);
const messageList = ref<HTMLElement | null>(null);
let controller: AbortController | null = null;

const stages: RouteStage[] = [
  { key: "topic", label: "选题", state: "completed", status_text: "完成" },
  { key: "script", label: "文案", state: "current", status_text: "创作中" },
  { key: "video", label: "视频", state: "waiting", status_text: "等待方案" },
  { key: "publish", label: "分发", state: "waiting", status_text: "等待视频" },
  { key: "interaction", label: "互动", state: "waiting", status_text: "等待发布" },
];

const canSend = computed(() => input.value.trim().length > 0 && !loading.value);
const knowledgeStatusText = computed(() => {
  const usage = knowledgeUsage.value;
  if (!usage?.selected_base_count) return "";
  if (!referenceIsCurrent.value) {
    return `已选择 ${usage.selected_base_count} 个知识库，实际引用以本轮生成结果为准`;
  }
  if (usage.used_fragment_count > 0) {
    return `本轮匹配 ${usage.matched_fragment_count} 个片段，实际使用 ${usage.used_fragment_count} 个`;
  }
  if (usage.generation_mode === "no_match") return "本轮未检索到可引用片段";
  return "本轮未返回引用明细";
});
const quickPrompts = ["控制在60秒", "加强开头钩子", "换成更自然的语气", "生成视频方案"];

function displayContent(message: ChatMessage): string {
  if (message.role === "assistant" && message.content.trim().startsWith("{")) {
    try {
      const parsed = JSON.parse(message.content);
      if (parsed.title && parsed.scenes) return `已生成结构化方案：${parsed.title}`;
    } catch {
      // 保留原始内容
    }
  }
  return message.content;
}

async function scrollToBottom() {
  await nextTick();
  if (messageList.value) {
    messageList.value.scrollTop = messageList.value.scrollHeight;
  }
}

async function load() {
  initialLoading.value = true;
  try {
    const [topicResponse, conversationsResponse] = await Promise.all([
      api.get<Topic>(`/topics/${topicId}`),
      api.get<Conversation[]>(`/topics/${topicId}/conversations`),
    ]);
    topic.value = topicResponse.data;
    knowledgeUsage.value =
      (topicResponse.data.knowledge_usage_json as KnowledgeUsage) || null;
    const latest = conversationsResponse.data[0];
    if (latest) {
      conversationId.value = latest.id;
      messages.value = latest.messages_json || [];
      if (latest.current_script_id) generatedScriptId.value = latest.current_script_id;
    }
    await scrollToBottom();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "对话加载失败") });
  } finally {
    initialLoading.value = false;
  }
}

function applyQuickPrompt(prompt: string) {
  input.value = input.value ? `${input.value.trim()}，${prompt}` : prompt;
}

function handleEvent(event: SseEvent, assistantIndex: number) {
  if (event.type === "meta") {
    conversationId.value = Number(event.conversation_id);
    providerMode.value = event.provider_mode as "mock" | "live";
    if (event.knowledge_usage) {
      knowledgeUsage.value = event.knowledge_usage as unknown as KnowledgeUsage;
      referenceIsCurrent.value = true;
    }
  } else if (event.type === "chunk") {
    messages.value[assistantIndex].content += String(event.content || "");
    scrollToBottom();
  } else if (event.type === "script") {
    generatedPlan.value = event.content as unknown as ScriptPlan;
    generatedScriptId.value = Number(event.script_id);
    messages.value[assistantIndex].content = `已生成结构化方案：${generatedPlan.value.title}`;
  } else if (event.type === "error") {
    throw new Error(String(event.message || "生成失败"));
  }
}

async function send() {
  const content = input.value.trim();
  if (!content || loading.value) return;
  input.value = "";
  interrupted.value = false;
  referenceIsCurrent.value = false;
  messages.value.push({ role: "user", content });
  messages.value.push({ role: "assistant", content: "" });
  const assistantIndex = messages.value.length - 1;
  await scrollToBottom();

  controller = new AbortController();
  loading.value = true;
  try {
    await postSse(
      `/topics/${topicId}/chat`,
      { message: content, conversation_id: conversationId.value },
      controller.signal,
      (event) => handleEvent(event, assistantIndex),
    );
  } catch (error) {
    if (controller.signal.aborted) {
      interrupted.value = true;
      if (!messages.value[assistantIndex].content) {
        messages.value[assistantIndex].content = "生成已停止。";
      }
    } else {
      interrupted.value = true;
      showToast({
        type: "fail",
        message: error instanceof Error ? error.message : "生成连接中断",
      });
    }
  } finally {
    loading.value = false;
    controller = null;
    await scrollToBottom();
  }
}

function stop() {
  controller?.abort();
}

onMounted(load);
onBeforeUnmount(() => controller?.abort());
</script>

<template>
  <div class="chat-page">
    <ZyTopBar
      :title="topic?.title || '文案生成'"
      action-label="内容库"
      @action="router.push('/content')"
    />

    <section class="chat-route">
      <ProductionRoute :stages="stages" compact />
    </section>

    <aside v-if="knowledgeUsage?.selected_base_count" class="knowledge-context">
      <van-icon name="records-o" />
      <span>
        {{ knowledgeStatusText }}
      </span>
      <button type="button" @click="router.push('/profile/knowledge-bases')">查看</button>
    </aside>

    <main ref="messageList" class="chat-messages" aria-live="polite">
      <van-skeleton v-if="initialLoading" :row="7" />
      <template v-else>
        <section v-if="!messages.length" class="chat-welcome">
          <span class="ai-avatar" aria-hidden="true">AI</span>
          <div>
            <h1>从这个选题开始创作</h1>
            <p>
              你可以先让我梳理内容，再要求生成具体时长的视频方案。结构化方案会经过字段和时长校验。
            </p>
          </div>
        </section>

        <article
          v-for="(message, index) in messages"
          :key="`${index}-${message.created_at || ''}`"
          class="message"
          :class="`is-${message.role}`"
        >
          <span v-if="message.role === 'assistant'" class="message__source">AI</span>
          <div>
            <p v-if="message.content">{{ displayContent(message) }}</p>
            <span v-else-if="loading && index === messages.length - 1" class="streaming">
              <i /><i /><i />
              正在生成文案
            </span>
          </div>
        </article>

        <div v-if="providerMode === 'mock'" class="mode-notice">
          <van-icon name="warning-o" />
          <span>以上内容来自本地演示服务，不应直接用于发布。</span>
        </div>

        <section v-if="generatedPlan && generatedScriptId" class="plan-preview surface">
          <div>
            <span>结构化方案 · {{ generatedPlan.total_duration }} 秒</span>
            <h2>{{ generatedPlan.title }}</h2>
            <p>{{ generatedPlan.scenes.length }} 个分镜，已通过结构校验。</p>
          </div>
          <van-button
            type="primary"
            size="small"
            round
            @click="router.push(`/content/scripts/${generatedScriptId}/edit`)"
          >
            编辑方案
          </van-button>
        </section>

        <div v-if="interrupted" class="connection-notice" role="alert">
          <van-icon name="warning-o" />
          连接已中断，已收到的内容已保留。你可以修改指令后继续生成。
        </div>
      </template>
    </main>

    <footer class="chat-composer">
      <div class="quick-prompts" aria-label="快捷指令">
        <button
          v-for="prompt in quickPrompts"
          :key="prompt"
          type="button"
          :disabled="loading"
          @click="applyQuickPrompt(prompt)"
        >
          {{ prompt }}
        </button>
      </div>
      <div class="chat-input surface">
        <textarea
          v-model="input"
          rows="2"
          maxlength="4000"
          placeholder="继续描述你的要求…"
          aria-label="文案生成指令"
          :disabled="loading"
          @keydown.ctrl.enter.prevent="send"
        />
        <button
          v-if="loading"
          type="button"
          class="stop-button"
          aria-label="停止生成"
          @click="stop"
        >
          <van-icon name="stop-circle-o" />
        </button>
        <button
          v-else
          type="button"
          class="send-button"
          aria-label="发送指令"
          :disabled="!canSend"
          @click="send"
        >
          <van-icon name="guide-o" />
        </button>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.chat-page {
  min-height: 100vh;
  background: var(--zy-color-bg);
}

.chat-route {
  position: sticky;
  z-index: 15;
  top: calc(56px + env(safe-area-inset-top));
  padding: 8px var(--zy-space-page) 10px;
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface);
}

.chat-messages {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: calc(100vh - 240px);
  padding: 18px var(--zy-space-page) 210px;
}

.knowledge-context {
  display: grid;
  grid-template-columns: 20px 1fr auto;
  gap: 7px;
  align-items: center;
  min-height: 44px;
  padding: 7px var(--zy-space-page);
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 11px;
}

.knowledge-context button {
  min-width: 44px;
  min-height: 36px;
  border: 0;
  background: transparent;
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 600;
}

.chat-welcome {
  display: grid;
  grid-template-columns: 38px 1fr;
  gap: 12px;
  padding: 16px;
  border-radius: var(--zy-radius-md);
  background: var(--zy-color-brand-soft);
}

.ai-avatar,
.message__source {
  display: grid;
  flex: 0 0 auto;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: var(--zy-color-brand);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  place-items: center;
}

.chat-welcome h1 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 16px;
  line-height: 24px;
}

.chat-welcome p {
  margin: 5px 0 0;
  color: var(--zy-color-text);
  font-size: 13px;
  line-height: 21px;
}

.message {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  max-width: 92%;
}

.message > div {
  padding: 12px 14px;
  border-radius: 4px var(--zy-radius-md) var(--zy-radius-md);
  background: var(--zy-color-surface);
  color: var(--zy-color-text);
}

.message p {
  margin: 0;
  white-space: pre-wrap;
}

.message.is-user {
  align-self: flex-end;
}

.message.is-user > div {
  border-radius: var(--zy-radius-md) 4px var(--zy-radius-md) var(--zy-radius-md);
  background: var(--zy-color-ink);
  color: #fff;
}

.streaming {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.streaming i {
  display: inline-block;
  width: 5px;
  height: 5px;
  margin-right: 3px;
  border-radius: 50%;
  background: var(--zy-color-brand);
  animation: pulse 1.1s ease-in-out infinite;
}

.streaming i:nth-child(2) {
  animation-delay: 0.15s;
}

.streaming i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 0.35;
  }
  50% {
    opacity: 1;
  }
}

.plan-preview {
  display: flex;
  gap: 12px;
  justify-content: space-between;
  align-items: center;
  padding: 14px;
  border-color: var(--zy-color-brand);
}

.plan-preview span {
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 600;
}

.plan-preview h2 {
  margin: 3px 0 0;
  color: var(--zy-color-ink);
  font-size: 15px;
  line-height: 22px;
}

.plan-preview p {
  margin: 3px 0 0;
  color: var(--zy-color-muted);
  font-size: 11px;
}

.connection-notice {
  display: flex;
  gap: 8px;
  padding: 12px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
  font-size: 12px;
}

.chat-composer {
  position: fixed;
  z-index: 30;
  right: 0;
  bottom: 0;
  left: 0;
  padding: 8px var(--zy-space-page) max(12px, env(safe-area-inset-bottom));
  border-top: 1px solid var(--zy-color-line);
  background: var(--zy-color-bg);
  box-shadow: 0 -8px 24px rgba(16, 38, 56, 0.08);
}

.quick-prompts {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
  overflow-x: auto;
  scrollbar-width: none;
}

.quick-prompts button {
  flex: 0 0 auto;
  min-height: 34px;
  padding: 0 11px;
  border: 1px solid var(--zy-color-line);
  border-radius: 999px;
  background: var(--zy-color-surface);
  color: var(--zy-color-text);
  font-size: 12px;
}

.chat-input {
  display: grid;
  grid-template-columns: 1fr 44px;
  gap: 8px;
  align-items: end;
  min-height: 64px;
  padding: 8px;
}

.chat-input textarea {
  max-height: 132px;
  padding: 7px 8px;
  resize: none;
  border: 0;
  outline: none;
  color: var(--zy-color-ink);
  line-height: 21px;
}

.send-button,
.stop-button {
  display: grid;
  width: 44px;
  height: 44px;
  border: 0;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-brand);
  color: #fff;
  font-size: 20px;
  place-items: center;
}

.send-button:disabled {
  background: var(--zy-color-surface-2);
  color: var(--zy-color-placeholder);
}

.stop-button {
  background: var(--zy-color-danger);
}
</style>
