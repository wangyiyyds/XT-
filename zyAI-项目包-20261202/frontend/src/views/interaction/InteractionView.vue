<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import type {
  Capabilities,
  CommentRecord,
  ListResponse,
  MessageThread,
} from "@/types/api";

const router = useRouter();
const activeTab = ref(0);
const comments = ref<CommentRecord[]>([]);
const threads = ref<MessageThread[]>([]);
const capabilities = ref<Capabilities | null>(null);
const loading = ref(true);
const syncing = ref(false);
const replying = ref<number | null>(null);
const replyDrafts = reactive<Record<number, string>>({});

const commentCapabilityReady = computed(() =>
  Object.values(capabilities.value?.platforms || {}).some((item) => item.comments),
);
const messageCapabilityReady = computed(() =>
  Object.values(capabilities.value?.platforms || {}).some((item) => item.messages),
);

function platformLabel(platform: string) {
  return { douyin: "抖音", kuaishou: "快手", wechat: "视频号" }[platform] || platform;
}

async function load() {
  loading.value = true;
  try {
    const [commentResponse, threadResponse, capabilityResponse] = await Promise.all([
      api.get<ListResponse<CommentRecord>>("/comments"),
      api.get<{ items: MessageThread[] }>("/messages"),
      api.get<Capabilities>("/system/capabilities"),
    ]);
    comments.value = commentResponse.data.items;
    threads.value = threadResponse.data.items;
    capabilities.value = capabilityResponse.data;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "互动数据加载失败") });
  } finally {
    loading.value = false;
  }
}

async function sync() {
  syncing.value = true;
  try {
    await api.post("/interactions/sync");
    showToast("同步任务已提交，请稍后刷新");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "同步任务提交失败") });
  } finally {
    syncing.value = false;
  }
}

async function suggest(comment: CommentRecord) {
  replying.value = comment.id;
  try {
    const response = await api.post<{ suggestions: string[]; provider_mode: string }>(
      `/comments/${comment.id}/ai-reply`,
    );
    replyDrafts[comment.id] = response.data.suggestions[0] || "";
    if (response.data.provider_mode === "mock") {
      showToast("当前为演示文案，请人工确认后发送");
    }
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "回复建议生成失败") });
  } finally {
    replying.value = null;
  }
}

async function reply(comment: CommentRecord) {
  const content = replyDrafts[comment.id]?.trim();
  if (!content) {
    showToast("请输入回复内容");
    return;
  }
  replying.value = comment.id;
  try {
    const response = await api.post<CommentRecord>(`/comments/${comment.id}/reply`, { content });
    const index = comments.value.findIndex((item) => item.id === comment.id);
    if (index >= 0) comments.value[index] = response.data;
    replyDrafts[comment.id] = "";
    showToast("回复已提交到平台");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "评论回复失败") });
  } finally {
    replying.value = null;
  }
}

onMounted(load);
</script>

<template>
  <main class="page interaction-page">
    <header class="interaction-header">
      <div>
        <p>所有平台的一处收件箱</p>
        <h1 class="page-title">互动</h1>
      </div>
      <van-button
        size="small"
        round
        plain
        icon="replay"
        :loading="syncing"
        @click="sync"
      >
        同步
      </van-button>
    </header>

    <van-tabs
      v-model:active="activeTab"
      color="var(--zy-color-brand)"
      title-active-color="var(--zy-color-ink)"
    >
      <van-tab :title="`评论 ${comments.length || ''}`">
        <div class="interaction-content">
          <van-skeleton v-if="loading" :row="6" />
          <template v-else>
            <CapabilityNotice
              v-if="!commentCapabilityReady"
              title="评论权限尚未开通"
              description="程序已支持官方同步与回复；请先为平台应用申请评论权限并完成账号授权。"
              tone="warning"
              action-label="查看平台账号"
              @action="router.push('/profile/accounts')"
            />
            <section v-if="comments.length" class="comment-list">
              <article v-for="comment in comments" :key="comment.id" class="comment-card surface">
                <header>
                  <div class="comment-avatar">
                    <img v-if="comment.platform_user_avatar" :src="comment.platform_user_avatar" alt="" />
                    <span v-else>{{ comment.platform_user_name.slice(0, 1) }}</span>
                  </div>
                  <div>
                    <strong>{{ comment.platform_user_name }}</strong>
                    <p>{{ platformLabel(comment.platform) }} · {{ new Date(comment.created_at).toLocaleString("zh-CN") }}</p>
                  </div>
                  <i :class="`is-${comment.sentiment}`">
                    {{ { positive: "正向", negative: "负向", neutral: "中性" }[comment.sentiment] || "中性" }}
                  </i>
                </header>
                <blockquote>{{ comment.content }}</blockquote>
                <p v-if="comment.reply_status === 'replied'" class="replied">
                  已回复：{{ comment.reply_content }}
                </p>
                <template v-else>
                  <van-field
                    v-model="replyDrafts[comment.id]"
                    type="textarea"
                    rows="2"
                    autosize
                    maxlength="500"
                    placeholder="输入回复，发送前请人工确认"
                  />
                  <div class="comment-actions">
                    <van-button
                      size="small"
                      round
                      plain
                      :loading="replying === comment.id"
                      @click="suggest(comment)"
                    >
                      AI 建议
                    </van-button>
                    <van-button
                      size="small"
                      round
                      type="primary"
                      :loading="replying === comment.id"
                      @click="reply(comment)"
                    >
                      回复到平台
                    </van-button>
                  </div>
                </template>
              </article>
            </section>
            <div v-else class="surface">
              <ZyEmptyState
                title="当前没有评论"
                description="完成发布并取得评论权限后，真实评论会同步到这里。"
                icon="comment-o"
              />
            </div>
          </template>
        </div>
      </van-tab>

      <van-tab :title="`私信 ${threads.length || ''}`">
        <div class="interaction-content">
          <van-skeleton v-if="loading" :row="6" />
          <template v-else>
            <CapabilityNotice
              v-if="!messageCapabilityReady"
              title="私信是平台特殊权限"
              description="只有开放平台审核通过并下发消息接口后，配置对应路径才会启用收发能力。"
              tone="warning"
            />
            <section v-if="threads.length" class="thread-list surface">
              <button
                v-for="thread in threads"
                :key="`${thread.social_account_id}-${thread.platform_user_id}`"
                type="button"
                @click="
                  router.push(
                    `/interaction/messages/${thread.social_account_id}/${encodeURIComponent(thread.platform_user_id)}`,
                  )
                "
              >
                <span>{{ thread.platform_user_name.slice(0, 1) }}</span>
                <div>
                  <strong>{{ thread.platform_user_name }}</strong>
                  <p>{{ platformLabel(thread.platform) }} · {{ thread.last_message }}</p>
                </div>
                <i v-if="thread.unread_count">{{ thread.unread_count }}</i>
                <van-icon v-else name="arrow" />
              </button>
            </section>
            <div v-else class="surface">
              <ZyEmptyState
                title="当前没有私信"
                description="取得平台消息权限后，真实会话会同步到这里。"
                icon="chat-o"
              />
            </div>
          </template>
        </div>
      </van-tab>
    </van-tabs>
  </main>
</template>

<style scoped>
.interaction-page {
  padding-right: 0;
  padding-left: 0;
}

.interaction-header,
.interaction-content {
  padding-right: var(--zy-space-page);
  padding-left: var(--zy-space-page);
}

.interaction-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.interaction-header p {
  margin: 0 0 2px;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.interaction-content {
  display: grid;
  gap: 16px;
  padding-top: 18px;
}

.comment-list {
  display: grid;
  gap: 12px;
}

.comment-card {
  overflow: hidden;
  padding: 14px;
}

.comment-card header {
  display: grid;
  grid-template-columns: 40px 1fr auto;
  gap: 10px;
  align-items: center;
}

.comment-avatar {
  display: grid;
  overflow: hidden;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-weight: 700;
  place-items: center;
}

.comment-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.comment-card header strong,
.comment-card header p {
  display: block;
  margin: 0;
}

.comment-card header strong {
  color: var(--zy-color-ink);
}

.comment-card header p {
  color: var(--zy-color-muted);
  font-size: 10px;
}

.comment-card header i {
  padding: 3px 7px;
  border-radius: 999px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 10px;
  font-style: normal;
}

.comment-card header i.is-positive {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.comment-card header i.is-negative {
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
}

.comment-card blockquote {
  margin: 12px 0;
  color: var(--zy-color-ink);
  font-size: 14px;
}

.comment-card .van-field {
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-bg);
}

.comment-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.replied {
  margin: 10px 0 0;
  padding: 10px 12px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
  font-size: 12px;
}

.thread-list {
  overflow: hidden;
}

.thread-list button {
  display: grid;
  grid-template-columns: 44px 1fr 24px;
  gap: 12px;
  align-items: center;
  width: 100%;
  min-height: 76px;
  padding: 12px 14px;
  border: 0;
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface);
  text-align: left;
}

.thread-list button:last-child {
  border-bottom: 0;
}

.thread-list button > span {
  display: grid;
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-weight: 700;
  place-items: center;
}

.thread-list strong,
.thread-list p {
  display: block;
  overflow: hidden;
  margin: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.thread-list strong {
  color: var(--zy-color-ink);
}

.thread-list p {
  margin-top: 2px;
  color: var(--zy-color-muted);
  font-size: 11px;
}

.thread-list i {
  display: grid;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: 10px;
  background: var(--zy-color-danger);
  color: #fff;
  font-size: 10px;
  font-style: normal;
  place-items: center;
}
</style>
