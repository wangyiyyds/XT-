<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  Capabilities,
  ScriptRecord,
  SocialAccount,
  VideoTask,
} from "@/types/api";

const route = useRoute();
const router = useRouter();
const taskId = Number(route.params.id);
const task = ref<VideoTask | null>(null);
const script = ref<ScriptRecord | null>(null);
const capabilities = ref<Capabilities | null>(null);
const accounts = ref<SocialAccount[]>([]);
const platforms = ref<string[]>([]);
const title = ref("");
const hashtags = ref("");
const scheduleEnabled = ref(false);
const scheduledAt = ref("");
const loading = ref(true);
const submitting = ref(false);

const accountPlatforms = computed(() => new Set(accounts.value.filter((item) => item.status === "active").map((item) => item.platform)));
const platformRows = computed(() => [
  {
    key: "douyin",
    label: "抖音",
    detail: accountPlatforms.value.has("douyin") ? "账号已授权" : "需完成官方 OAuth 授权",
    enabled: Boolean(capabilities.value?.platforms.douyin?.configured && accountPlatforms.value.has("douyin")),
  },
  {
    key: "kuaishou",
    label: "快手",
    detail: accountPlatforms.value.has("kuaishou") ? "账号已授权" : "需完成官方 OAuth 授权",
    enabled: Boolean(capabilities.value?.platforms.kuaishou?.configured && accountPlatforms.value.has("kuaishou")),
  },
  {
    key: "wechat",
    label: "视频号",
    detail: capabilities.value?.platforms.wechat?.auto_publish ? "已启用官方发布" : "生成手动发布交接单",
    enabled: true,
  },
]);

async function load() {
  loading.value = true;
  try {
    const [taskResponse, capabilityResponse, accountResponse] = await Promise.all([
      api.get<VideoTask>(`/video-tasks/${taskId}`),
      api.get<Capabilities>("/system/capabilities"),
      api.get<{ items: SocialAccount[] }>("/social-accounts"),
    ]);
    task.value = taskResponse.data;
    capabilities.value = capabilityResponse.data;
    accounts.value = accountResponse.data.items;
    script.value = (await api.get<ScriptRecord>(`/scripts/${task.value.script_id}`)).data;
    title.value = script.value.title;
    hashtags.value = script.value.content_json.hashtags.join(" ");
    platforms.value = platformRows.value.filter((item) => item.enabled).map((item) => item.key);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "分发配置加载失败") });
  } finally {
    loading.value = false;
  }
}

async function submit() {
  if (!platforms.value.length) {
    showToast("请至少选择一个发布平台");
    return;
  }
  submitting.value = true;
  try {
    await api.post("/publish", {
      video_task_id: taskId,
      platforms: platforms.value,
      title: title.value.trim(),
      hashtags: hashtags.value.split(/[\s,，]+/).filter(Boolean),
      scheduled_at:
        scheduleEnabled.value && scheduledAt.value
          ? new Date(scheduledAt.value).toISOString()
          : null,
    });
    showToast("分发任务已创建");
    await router.replace({ path: "/content", query: { tab: "publish" } });
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "分发任务创建失败") });
  } finally {
    submitting.value = false;
  }
}

function togglePlatform(key: string, enabled: boolean) {
  if (!enabled) {
    router.push("/profile/accounts");
    return;
  }
  platforms.value = platforms.value.includes(key)
    ? platforms.value.filter((item) => item !== key)
    : [...platforms.value, key];
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="平台分发" />
  <main class="page page--detail publish-page">
    <van-skeleton v-if="loading" :row="9" />
    <template v-else-if="task && script">
      <section class="media-card surface">
        <img v-if="task.thumbnail_url" :src="task.thumbnail_url" alt="" />
        <div>
          <span>待分发成片</span>
          <h1>{{ script.title }}</h1>
          <p>{{ task.duration ?? "—" }} 秒 · 视频任务 #{{ task.id }}</p>
        </div>
      </section>

      <section class="publish-form surface">
        <h2 class="section-title">发布文案</h2>
        <van-field v-model="title" label="标题" maxlength="200" show-word-limit />
        <van-field
          v-model="hashtags"
          label="话题标签"
          type="textarea"
          rows="2"
          placeholder="#品牌 #知识"
        />
      </section>

      <section class="platform-panel surface">
        <div class="panel-title">
          <h2 class="section-title">发布平台</h2>
          <button type="button" @click="router.push('/profile/accounts')">账号管理</button>
        </div>
        <button
          v-for="item in platformRows"
          :key="item.key"
          type="button"
          class="platform-row"
          :class="{ selected: platforms.includes(item.key), disabled: !item.enabled }"
          @click="togglePlatform(item.key, item.enabled)"
        >
          <span class="platform-mark">{{ item.label.slice(0, 1) }}</span>
          <div><strong>{{ item.label }}</strong><small>{{ item.detail }}</small></div>
          <van-icon :name="platforms.includes(item.key) ? 'checked' : item.enabled ? 'circle' : 'warning-o'" />
        </button>
      </section>

      <CapabilityNotice
        v-if="platforms.includes('wechat') && !capabilities?.platforms.wechat?.auto_publish"
        title="视频号将生成手动交接单"
        description="系统会保留成片、封面、标题和标签；你在视频号助手完成上传后，再回来确认发布。"
      />

      <section class="schedule surface">
        <van-cell title="定时发布" label="由任务队列在指定时间提交到平台">
          <template #right-icon><van-switch v-model="scheduleEnabled" size="22" /></template>
        </van-cell>
        <van-field
          v-if="scheduleEnabled"
          v-model="scheduledAt"
          type="datetime-local"
          label="发布时间"
          required
        />
      </section>

      <van-button
        block
        round
        type="primary"
        :loading="submitting"
        :disabled="!platforms.length || !title.trim()"
        @click="submit"
      >
        {{ scheduleEnabled ? "创建定时分发" : "提交平台分发" }}
      </van-button>
    </template>
  </main>
</template>

<style scoped>
.publish-page {
  display: grid;
  gap: 16px;
  max-width: 720px;
  margin: 0 auto;
}

.media-card {
  display: grid;
  grid-template-columns: 74px 1fr;
  gap: 14px;
  align-items: center;
  padding: 12px;
}

.media-card img {
  width: 74px;
  height: 96px;
  border-radius: var(--zy-radius-sm);
  object-fit: cover;
}

.media-card span,
.media-card p {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.media-card h1 {
  margin: 3px 0;
  color: var(--zy-color-ink);
  font-size: 17px;
}

.media-card p {
  margin: 0;
}

.publish-form,
.platform-panel,
.schedule {
  overflow: hidden;
}

.publish-form > h2,
.panel-title {
  padding: 16px;
  border-bottom: 1px solid var(--zy-color-line);
}

.panel-title {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.panel-title button {
  min-height: 44px;
  border: 0;
  background: transparent;
  color: var(--zy-color-brand);
  font-weight: 600;
}

.platform-row {
  display: grid;
  grid-template-columns: 42px 1fr 24px;
  gap: 12px;
  align-items: center;
  width: 100%;
  min-height: 72px;
  padding: 12px 16px;
  border: 0;
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface);
  color: var(--zy-color-muted);
  text-align: left;
}

.platform-row:last-child {
  border-bottom: 0;
}

.platform-row.selected {
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
}

.platform-row.disabled {
  opacity: 0.72;
}

.platform-mark {
  display: grid;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-ink);
  font-weight: 700;
  place-items: center;
}

.platform-row strong,
.platform-row small {
  display: block;
}

.platform-row strong {
  color: var(--zy-color-ink);
}

.platform-row small {
  margin-top: 2px;
  color: var(--zy-color-muted);
}

.platform-row > .van-icon {
  font-size: 21px;
}
</style>
