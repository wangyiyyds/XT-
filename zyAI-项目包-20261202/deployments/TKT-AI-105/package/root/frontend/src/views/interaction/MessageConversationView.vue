<script setup lang="ts">
import { nextTick, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { DirectMessage } from "@/types/api";

const route = useRoute();
const accountId = Number(route.params.accountId);
const userId = String(route.params.userId);
const messages = ref<DirectMessage[]>([]);
const content = ref("");
const loading = ref(true);
const sending = ref(false);
const endAnchor = ref<HTMLElement | null>(null);

async function load() {
  loading.value = true;
  try {
    messages.value = (
      await api.get<{ items: DirectMessage[] }>(`/messages/${encodeURIComponent(userId)}`, {
        params: { social_account_id: accountId },
      })
    ).data.items;
    await nextTick();
    endAnchor.value?.scrollIntoView({ block: "end" });
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "私信记录加载失败") });
  } finally {
    loading.value = false;
  }
}

async function send() {
  const value = content.value.trim();
  if (!value) return;
  sending.value = true;
  try {
    const response = await api.post<DirectMessage>(`/messages/${encodeURIComponent(userId)}`, {
      social_account_id: accountId,
      content: value,
    });
    messages.value.push(response.data);
    content.value = "";
    await nextTick();
    endAnchor.value?.scrollIntoView({ behavior: "smooth", block: "end" });
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "私信发送失败") });
  } finally {
    sending.value = false;
  }
}

onMounted(load);
</script>

<template>
  <ZyTopBar :title="messages[0]?.platform_user_name || '私信会话'" />
  <main class="page message-page">
    <van-skeleton v-if="loading" :row="7" />
    <ZyEmptyState
      v-else-if="!messages.length"
      title="还没有消息"
      description="只有平台真实同步的私信会显示在此处。"
      icon="chat-o"
    />
    <section v-else class="message-list" aria-live="polite">
      <article
        v-for="message in messages"
        :key="message.id"
        :class="`is-${message.direction}`"
      >
        <p>{{ message.content }}</p>
        <time>{{ new Date(message.created_at).toLocaleString("zh-CN") }}</time>
      </article>
      <i ref="endAnchor" />
    </section>
  </main>
  <footer class="composer">
    <van-field
      v-model="content"
      type="textarea"
      rows="1"
      autosize
      maxlength="1000"
      placeholder="输入回复内容"
      @keydown.enter.exact.prevent="send"
    />
    <van-button type="primary" round :loading="sending" :disabled="!content.trim()" @click="send">
      发送
    </van-button>
  </footer>
</template>

<style scoped>
.message-page {
  padding-bottom: calc(84px + env(safe-area-inset-bottom));
}

.message-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-width: 720px;
  margin: 0 auto;
}

.message-list article {
  max-width: 82%;
}

.message-list article.is-outgoing {
  align-self: flex-end;
}

.message-list p {
  margin: 0;
  padding: 11px 13px;
  border: 1px solid var(--zy-color-line);
  border-radius: 4px 14px 14px;
  background: var(--zy-color-surface);
  color: var(--zy-color-ink);
}

.message-list .is-outgoing p {
  border-color: var(--zy-color-brand);
  border-radius: 14px 4px 14px 14px;
  background: var(--zy-color-brand);
  color: #fff;
}

.message-list time {
  display: block;
  margin-top: 3px;
  color: var(--zy-color-muted);
  font-size: 10px;
}

.message-list .is-outgoing time {
  text-align: right;
}

.composer {
  position: fixed;
  z-index: 30;
  right: 0;
  bottom: 0;
  left: 0;
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
  align-items: end;
  padding: 10px var(--zy-space-page) max(10px, env(safe-area-inset-bottom));
  border-top: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface);
}

.composer .van-field {
  border-radius: 18px;
  background: var(--zy-color-bg);
}
</style>
