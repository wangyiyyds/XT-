<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import type {
  ListResponse,
  PublishRecord,
  ScriptRecord,
  Topic,
  VideoTask,
} from "@/types/api";

const router = useRouter();
const route = useRoute();
const activeTab = ref(0);
const topics = ref<Topic[]>([]);
const scripts = ref<ScriptRecord[]>([]);
const videos = ref<VideoTask[]>([]);
const publishes = ref<PublishRecord[]>([]);
const loading = ref(true);

async function load() {
  loading.value = true;
  try {
    const [topicResponse, scriptResponse, videoResponse, publishResponse] = await Promise.all([
      api.get<ListResponse<Topic>>("/topics"),
      api.get<ListResponse<ScriptRecord>>("/scripts"),
      api.get<ListResponse<VideoTask>>("/video-tasks"),
      api.get<ListResponse<PublishRecord>>("/publish"),
    ]);
    topics.value = topicResponse.data.items;
    scripts.value = scriptResponse.data.items;
    videos.value = videoResponse.data.items;
    publishes.value = publishResponse.data.items;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "内容列表加载失败") });
  } finally {
    loading.value = false;
  }
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function videoStatus(status: string) {
  return {
    pending: "等待中",
    processing: "生成中",
    completed: "已完成",
    failed: "失败",
  }[status] || status;
}

function publishStatus(status: string) {
  return {
    pending: "等待发布",
    scheduled: "定时发布",
    publishing: "发布中",
    pending_review: "平台审核中",
    published: "已发布",
    waiting_manual: "待手动发布",
    failed: "失败",
  }[status] || status;
}

async function completeManual(record: PublishRecord) {
  try {
    await api.post(`/publish/${record.id}/manual-complete`);
    showToast("已标记为发布完成");
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "状态更新失败") });
  }
}

async function retryPublish(record: PublishRecord) {
  try {
    await api.post(`/publish/${record.id}/retry`);
    showToast("已重新提交发布");
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "重新发布失败") });
  }
}

onMounted(() => {
  const tab = String(route.query.tab || "");
  activeTab.value = { topic: 0, script: 1, video: 2, publish: 3 }[tab] ?? 0;
  load();
});
</script>

<template>
  <main class="page content-page">
    <header class="content-header">
      <div>
        <p>一条内容的完整档案</p>
        <h1 class="page-title">内容</h1>
      </div>
      <van-button type="primary" size="small" round icon="plus" @click="router.push('/content/topics/new')">
        新建
      </van-button>
    </header>

    <van-tabs
      v-model:active="activeTab"
      color="var(--zy-color-brand)"
      title-active-color="var(--zy-color-ink)"
      sticky
      offset-top="0"
    >
      <van-tab title="选题">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="topics.length" class="content-list surface">
          <RouterLink
            v-for="topic in topics"
            :key="topic.id"
            :to="`/content/topics/${topic.id}/chat`"
            class="content-row"
          >
            <span class="content-row__stage">选题</span>
            <div>
              <strong>{{ topic.title }}</strong>
              <p>{{ topic.raw_input }}</p>
              <small>{{ formatTime(topic.updated_at) }} · {{ topic.candidates_json.length }} 个候选</small>
            </div>
            <van-icon name="arrow" />
          </RouterLink>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState
            title="还没有选题"
            description="输入一句创作意图，生成第一组选题建议。"
            action-label="开始一个选题"
            icon="cluster-o"
            @action="router.push('/content/topics/new')"
          />
        </div>
      </van-tab>

      <van-tab title="方案">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="scripts.length" class="content-list surface">
          <RouterLink
            v-for="script in scripts"
            :key="script.id"
            :to="`/content/scripts/${script.id}/edit`"
            class="content-row"
          >
            <span class="content-row__stage" :class="{ confirmed: script.status === 'confirmed' }">
              {{ script.status === "confirmed" ? "已确认" : "草稿" }}
            </span>
            <div>
              <strong>{{ script.title }}</strong>
              <p>{{ script.total_duration }} 秒 · {{ script.content_json.scenes.length }} 个分镜</p>
              <small>版本 {{ script.version }} · {{ formatTime(script.created_at) }}</small>
            </div>
            <van-icon name="arrow" />
          </RouterLink>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState
            title="还没有视频方案"
            description="从选题进入对话，生成并保存结构化方案。"
            action-label="查看选题"
            @action="activeTab = 0"
          />
        </div>
      </van-tab>

      <van-tab title="视频">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="videos.length" class="content-list surface">
          <RouterLink
            v-for="video in videos"
            :key="video.id"
            :to="`/content/videos/${video.id}`"
            class="content-row"
          >
            <span
              class="content-row__stage"
              :class="{ confirmed: video.status === 'completed', failed: video.status === 'failed' }"
            >
              {{ videoStatus(video.status) }}
            </span>
            <div>
              <strong>视频任务 #{{ video.id }}</strong>
              <p>
                {{ video.status === "processing" ? `真实进度 ${video.progress}%` : `${video.duration ?? "—"} 秒` }}
              </p>
              <small>{{ formatTime(video.updated_at) }} · 重试 {{ video.retry_count }}/3</small>
            </div>
            <van-icon name="arrow" />
          </RouterLink>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState
            title="还没有视频任务"
            description="确认一份视频方案后，即可进入真实视频生成流程。"
            action-label="查看方案"
            icon="video-o"
            @action="activeTab = 1"
          />
        </div>
      </van-tab>

      <van-tab title="分发">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="publishes.length" class="publish-list">
          <article v-for="record in publishes" :key="record.id" class="publish-card surface">
            <header>
              <span>{{ { douyin: "抖音", kuaishou: "快手", wechat: "视频号" }[record.platform] }}</span>
              <i :class="`is-${record.status}`">{{ publishStatus(record.status) }}</i>
            </header>
            <h2>{{ record.title }}</h2>
            <p>{{ record.hashtags || "未设置话题标签" }}</p>
            <small>{{ formatTime(record.created_at) }}</small>
            <div v-if="record.status === 'waiting_manual'" class="record-actions">
              <a
                v-if="record.manual_handoff_json.video_url"
                :href="record.manual_handoff_json.video_url"
                target="_blank"
                rel="noopener"
              >
                下载成片
              </a>
              <button type="button" @click="completeManual(record)">已完成发布</button>
            </div>
            <div v-else-if="record.status === 'failed'" class="record-error">
              <p>{{ record.error_msg || "平台发布失败" }}</p>
              <button
                type="button"
                :disabled="record.retry_count >= 3"
                @click="retryPublish(record)"
              >
                {{ record.retry_count >= 3 ? "已达重试上限" : "重新发布" }}
              </button>
            </div>
          </article>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState
            title="还没有分发记录"
            description="视频生成完成后，可选择已授权的平台提交发布。"
            action-label="查看视频"
            icon="share-o"
            @action="activeTab = 2"
          />
        </div>
      </van-tab>
    </van-tabs>
  </main>
</template>

<style scoped>
.content-page {
  padding-right: 0;
  padding-left: 0;
}

.content-header,
.content-list,
.empty-wrap,
.unavailable-tab,
.tab-loading {
  margin-right: var(--zy-space-page);
  margin-left: var(--zy-space-page);
}

.content-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  padding-top: env(safe-area-inset-top);
}

.content-header p {
  margin: 0 0 2px;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.content-list {
  margin-top: 16px;
  overflow: hidden;
}

.content-row {
  display: grid;
  grid-template-columns: auto 1fr 20px;
  gap: 12px;
  align-items: center;
  min-height: 88px;
  padding: 14px;
  border-bottom: 1px solid var(--zy-color-line);
  color: inherit;
  text-decoration: none;
}

.content-row:last-child {
  border-bottom: 0;
}

.content-row__stage {
  align-self: start;
  margin-top: 2px;
  padding: 3px 7px;
  border-radius: 999px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 600;
}

.content-row__stage.confirmed {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.content-row__stage.failed {
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
}

.content-row div {
  min-width: 0;
}

.content-row strong,
.content-row p {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.content-row strong {
  color: var(--zy-color-ink);
  font-size: 14px;
}

.content-row p,
.content-row small {
  margin: 3px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.content-row > .van-icon {
  color: var(--zy-color-muted);
}

.empty-wrap,
.tab-loading {
  margin-top: 16px;
}

.publish-list {
  display: grid;
  gap: 12px;
  margin: 16px var(--zy-space-page) 0;
}

.publish-card {
  padding: 14px;
}

.publish-card header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.publish-card header > span {
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 650;
}

.publish-card header i {
  padding: 3px 7px;
  border-radius: 999px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 10px;
  font-style: normal;
}

.publish-card header i.is-published {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.publish-card header i.is-failed {
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
}

.publish-card h2 {
  margin: 8px 0 2px;
  color: var(--zy-color-ink);
  font-size: 15px;
}

.publish-card > p,
.publish-card > small {
  display: block;
  margin: 0;
  overflow: hidden;
  color: var(--zy-color-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-actions,
.record-error {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--zy-color-line);
}

.record-actions a,
.record-actions button,
.record-error button {
  display: grid;
  min-height: 44px;
  padding: 0 14px;
  border: 1px solid var(--zy-color-brand);
  border-radius: 999px;
  background: transparent;
  color: var(--zy-color-brand);
  font-weight: 600;
  text-decoration: none;
  place-items: center;
}

.record-error {
  justify-content: space-between;
}

.record-error p {
  flex: 1;
  margin: 0;
  color: var(--zy-color-danger);
  font-size: 11px;
}

.record-error button:disabled {
  opacity: 0.5;
}
</style>
