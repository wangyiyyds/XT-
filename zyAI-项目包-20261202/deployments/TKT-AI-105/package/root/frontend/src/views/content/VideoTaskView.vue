<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { VideoTask } from "@/types/api";

const route = useRoute();
const router = useRouter();
const taskId = Number(route.params.id);
const task = ref<VideoTask | null>(null);
const loading = ref(true);
const retrying = ref(false);
let timer: number | undefined;

const active = computed(() => ["pending", "processing"].includes(task.value?.status || ""));
const providerLabel = computed(() => {
  const labels: Record<string, string> = {
    classic: "经典智能合成",
    seedance_2: "Seedance 2.0",
    gemini_omni: "Gemini Omni",
    happyhorse: "HappyHorse",
  };
  return labels[task.value?.settings_json.video_provider || "classic"] || "视频模型";
});
const statusLabel = computed(() => {
  const labels: Record<string, string> = {
    pending: "等待处理",
    processing: "正在生成",
    completed: "视频已生成",
    failed: "生成失败",
  };
  return labels[task.value?.status || ""] || task.value?.status || "未知状态";
});

async function load(silent = false) {
  if (!silent) loading.value = true;
  try {
    task.value = (await api.get<VideoTask>(`/video-tasks/${taskId}/progress`)).data;
    if (active.value) schedulePoll();
  } catch (error) {
    if (!silent) showToast({ type: "fail", message: errorMessage(error, "任务加载失败") });
  } finally {
    loading.value = false;
  }
}

function schedulePoll() {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => load(true), 2500);
}

async function retry() {
  try {
    await showConfirmDialog({
      title: "重新生成视频？",
      message:
        task.value?.settings_json.video_provider &&
        task.value.settings_json.video_provider !== "classic"
          ? "系统会优先恢复原供应商任务；如果供应商没有任务编号，不会自动重复发起付费请求。"
          : "会重新执行语音、素材、合成与上传流程。",
      confirmButtonText: "重新生成",
    });
  } catch {
    return;
  }
  retrying.value = true;
  try {
    task.value = (await api.post<VideoTask>(`/video-tasks/${taskId}/retry`)).data;
    schedulePoll();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "任务重试失败") });
  } finally {
    retrying.value = false;
  }
}

onMounted(() => load());
onBeforeUnmount(() => window.clearTimeout(timer));
</script>

<template>
  <ZyTopBar title="视频任务" />
  <main class="page page--detail task-page">
    <van-skeleton v-if="loading" :row="8" />
    <template v-else-if="task">
      <section class="task-status surface" :class="`is-${task.status}`">
        <div class="status-icon" aria-hidden="true">
          <van-loading v-if="active" size="26" color="var(--zy-color-brand)" />
          <van-icon v-else :name="task.status === 'completed' ? 'passed' : 'warning-o'" />
        </div>
        <div>
          <span>{{ statusLabel }}</span>
          <h1>视频任务 #{{ task.id }}</h1>
          <p v-if="active">当前进度 {{ task.progress }}%，页面会自动更新。</p>
          <p v-else-if="task.completed_at">完成于 {{ new Date(task.completed_at).toLocaleString("zh-CN") }}</p>
        </div>
      </section>

      <van-progress
        v-if="active"
        :percentage="task.progress"
        stroke-width="8"
        color="var(--zy-color-brand)"
      />

      <CapabilityNotice
        v-if="task.status === 'failed'"
        title="本次生成没有完成"
        :description="task.error_msg || '请查看 Worker 日志后重试。'"
        tone="danger"
      />

      <section v-if="task.status === 'completed' && task.video_url" class="preview surface">
        <video controls playsinline preload="metadata" :poster="task.thumbnail_url || undefined">
          <source :src="task.video_url" type="video/mp4" />
          当前浏览器不支持视频预览。
        </video>
        <div>
          <h2 class="section-title">成片已就绪</h2>
          <p>{{ task.duration ?? "—" }} 秒 · {{ providerLabel }}</p>
        </div>
      </section>

      <section class="detail surface">
        <van-cell title="任务状态" :value="statusLabel" />
        <van-cell title="生成模型" :value="providerLabel" />
        <van-cell
          v-if="task.settings_json.provider_model"
          title="模型版本"
          :value="task.settings_json.provider_model"
        />
        <van-cell
          v-if="task.settings_json.aspect_ratio"
          title="视频规格"
          :value="`${task.duration ?? '—'} 秒 · ${task.settings_json.aspect_ratio}`"
        />
        <van-cell title="重试次数" :value="`${task.retry_count} / 3`" />
        <van-cell title="创建时间" :value="new Date(task.created_at).toLocaleString('zh-CN')" />
      </section>

      <van-button
        v-if="task.status === 'completed'"
        block
        round
        type="primary"
        @click="router.push(`/content/videos/${task.id}/publish`)"
      >
        进入平台分发
      </van-button>
      <van-button
        v-else-if="task.status === 'failed'"
        block
        round
        type="primary"
        :loading="retrying"
        :disabled="task.retry_count >= 3"
        @click="retry"
      >
        {{ task.retry_count >= 3 ? "已达到最大重试次数" : "重新生成" }}
      </van-button>
    </template>
  </main>
</template>

<style scoped>
.task-page {
  display: grid;
  gap: 16px;
  max-width: 720px;
  margin: 0 auto;
}

.task-status {
  display: grid;
  grid-template-columns: 52px 1fr;
  gap: 14px;
  align-items: center;
  padding: 18px;
}

.status-icon {
  display: grid;
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 28px;
  place-items: center;
}

.task-status.is-completed .status-icon {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.task-status.is-failed .status-icon {
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
}

.task-status span {
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 650;
}

.task-status h1 {
  margin: 2px 0;
  color: var(--zy-color-ink);
  font-size: 20px;
}

.task-status p,
.preview p {
  margin: 0;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.preview {
  overflow: hidden;
}

.preview video {
  display: block;
  width: 100%;
  max-height: 62vh;
  background: #0f1b24;
}

.preview > div {
  padding: 14px 16px 16px;
}

.preview p {
  margin-top: 3px;
}

.detail {
  overflow: hidden;
}
</style>
