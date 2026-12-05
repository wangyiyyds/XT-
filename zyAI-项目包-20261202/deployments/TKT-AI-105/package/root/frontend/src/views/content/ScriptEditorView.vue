<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { Capabilities, ScriptPlan, ScriptRecord, ScriptScene } from "@/types/api";

const route = useRoute();
const router = useRouter();
const scriptId = Number(route.params.id);
const record = ref<ScriptRecord | null>(null);
const plan = ref<ScriptPlan | null>(null);
const hashtags = ref("");
const capabilities = ref<Capabilities | null>(null);
const loading = ref(true);
const saving = ref(false);
const saveStatus = ref<"idle" | "saved" | "error">("idle");

const sceneDuration = computed(() =>
  plan.value?.scenes.reduce((total, scene) => total + Number(scene.duration || 0), 0) || 0,
);
const durationMismatch = computed(
  () => plan.value && Math.abs(sceneDuration.value - Number(plan.value.total_duration)) > 5,
);

async function load() {
  loading.value = true;
  try {
    const [scriptResponse, capabilityResponse] = await Promise.all([
      api.get<ScriptRecord>(`/scripts/${scriptId}`),
      api.get<Capabilities>("/system/capabilities"),
    ]);
    record.value = scriptResponse.data;
    plan.value = structuredClone(scriptResponse.data.content_json);
    hashtags.value = plan.value.hashtags.join(" ");
    capabilities.value = capabilityResponse.data;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "方案加载失败") });
  } finally {
    loading.value = false;
  }
}

function normalizePlan(): ScriptPlan {
  if (!plan.value) throw new Error("方案尚未加载");
  return {
    ...plan.value,
    total_duration: Number(plan.value.total_duration),
    hashtags: hashtags.value
      .split(/[\s,，]+/)
      .map((tag) => tag.trim())
      .filter(Boolean)
      .map((tag) => (tag.startsWith("#") ? tag : `#${tag}`)),
    scenes: plan.value.scenes.map((scene, index) => ({
      ...scene,
      index: index + 1,
      duration: Number(scene.duration),
    })),
  };
}

async function save(status: "draft" | "confirmed" = "draft"): Promise<boolean> {
  if (!plan.value || durationMismatch.value) {
    showToast({ type: "fail", message: "请先修正分镜时长与总时长的误差" });
    return false;
  }
  saving.value = true;
  saveStatus.value = "idle";
  try {
    const content = normalizePlan();
    const response = await api.put<ScriptRecord>(`/scripts/${scriptId}`, { content, status });
    record.value = response.data;
    plan.value = structuredClone(response.data.content_json);
    saveStatus.value = "saved";
    showToast(status === "confirmed" ? "方案已确认" : "草稿已保存");
    return true;
  } catch (error) {
    saveStatus.value = "error";
    showToast({ type: "fail", message: errorMessage(error, "方案保存失败") });
    return false;
  } finally {
    saving.value = false;
  }
}

async function confirmPlan() {
  try {
    await showConfirmDialog({
      title: "确认当前方案",
      message: capabilities.value?.video.configured
        ? "确认后可创建视频生成任务。"
        : "视频服务尚未接通；本次只确认方案，不会创建虚假生成任务。",
      confirmButtonText: "确认方案",
    });
  } catch {
    return;
  }
  if (await save("confirmed")) {
    await router.push(`/content/scripts/${scriptId}/video`);
  }
}

function moveScene(index: number, direction: -1 | 1) {
  if (!plan.value) return;
  const target = index + direction;
  if (target < 0 || target >= plan.value.scenes.length) return;
  const [scene] = plan.value.scenes.splice(index, 1);
  plan.value.scenes.splice(target, 0, scene);
  plan.value.scenes.forEach((item, itemIndex) => (item.index = itemIndex + 1));
  saveStatus.value = "idle";
}

function addScene() {
  if (!plan.value) return;
  const scene: ScriptScene = {
    index: plan.value.scenes.length + 1,
    duration: 5,
    narration: "",
    visual_description: "",
    text_overlay: "",
  };
  plan.value.scenes.push(scene);
  saveStatus.value = "idle";
}

async function removeScene(index: number) {
  if (!plan.value || plan.value.scenes.length <= 1) return;
  try {
    await showConfirmDialog({
      title: "删除这个分镜？",
      message: "删除后仍需保存方案才会写入。",
      confirmButtonText: "删除",
      confirmButtonColor: "var(--zy-color-danger)",
    });
  } catch {
    return;
  }
  plan.value.scenes.splice(index, 1);
  plan.value.scenes.forEach((item, itemIndex) => (item.index = itemIndex + 1));
  saveStatus.value = "idle";
}

onMounted(load);
</script>

<template>
  <ZyTopBar
    :title="record ? `方案 v${record.version}` : '方案编辑'"
    :action-label="saveStatus === 'saved' ? '已保存' : saveStatus === 'error' ? '保存失败' : ''"
  />
  <main class="page page--detail script-editor">
    <van-skeleton v-if="loading" :row="10" />
    <template v-else-if="plan && record">
      <CapabilityNotice
        v-if="!capabilities?.video.configured"
        title="视频服务尚未接通"
        description="你可以完成并确认方案；TTS、素材与 FFmpeg Worker 接通前不会创建生成任务。"
        tone="warning"
      />

      <section class="editor-section surface">
        <h1>方案信息</h1>
        <van-field v-model="plan.title" label="标题" maxlength="200" />
        <van-field
          v-model.number="plan.total_duration"
          type="digit"
          label="目标时长"
          suffix="秒"
        />
        <van-field v-model="hashtags" label="话题标签" placeholder="#品牌 #知识" />
        <van-field
          v-model="plan.bgm_suggestion"
          type="textarea"
          rows="2"
          autosize
          label="BGM 建议"
          maxlength="300"
        />
        <div class="platform-field">
          <span>目标平台</span>
          <van-radio-group v-model="plan.target_platform" direction="horizontal">
            <van-radio name="douyin">抖音</van-radio>
            <van-radio name="kuaishou">快手</van-radio>
            <van-radio name="wechat">视频号</van-radio>
          </van-radio-group>
        </div>
      </section>

      <section class="duration-check" :class="{ warning: durationMismatch }">
        <span>分镜合计 {{ sceneDuration }} 秒</span>
        <span>目标 {{ plan.total_duration }} 秒</span>
        <p v-if="durationMismatch">误差超过 5 秒，需调整后才能确认方案。</p>
      </section>

      <section class="scene-section">
        <div class="scene-heading">
          <div>
            <h2 class="section-title">分镜脚本</h2>
            <span>{{ plan.scenes.length }} 个分镜</span>
          </div>
          <van-button size="small" plain round icon="plus" @click="addScene">添加</van-button>
        </div>

        <article v-for="(scene, index) in plan.scenes" :key="scene.index" class="scene-row surface">
          <header>
            <span>分镜 {{ index + 1 }}</span>
            <div>
              <button
                type="button"
                aria-label="上移分镜"
                :disabled="index === 0"
                @click="moveScene(index, -1)"
              >
                <van-icon name="arrow-up" />
              </button>
              <button
                type="button"
                aria-label="下移分镜"
                :disabled="index === plan.scenes.length - 1"
                @click="moveScene(index, 1)"
              >
                <van-icon name="arrow-down" />
              </button>
              <button
                type="button"
                class="danger"
                aria-label="删除分镜"
                :disabled="plan.scenes.length <= 1"
                @click="removeScene(index)"
              >
                <van-icon name="delete-o" />
              </button>
            </div>
          </header>
          <van-field v-model.number="scene.duration" type="digit" label="时长" suffix="秒" />
          <van-field
            v-model="scene.narration"
            type="textarea"
            rows="3"
            autosize
            label="旁白"
            placeholder="这段画面要说什么"
          />
          <van-field
            v-model="scene.visual_description"
            type="textarea"
            rows="3"
            autosize
            label="画面"
            placeholder="描述主体、环境、镜头与构图"
          />
          <van-field
            v-model="scene.text_overlay"
            label="字幕"
            maxlength="30"
            show-word-limit
          />
        </article>
      </section>
    </template>
  </main>

  <footer v-if="plan" class="editor-actions">
    <van-button plain round :loading="saving" @click="save('draft')">保存草稿</van-button>
    <van-button
      type="primary"
      round
      :loading="saving"
      :disabled="Boolean(durationMismatch)"
      @click="confirmPlan"
    >
      确认并进入视频
    </van-button>
  </footer>
</template>

<style scoped>
.script-editor {
  display: flex;
  flex-direction: column;
  gap: 18px;
  max-width: 760px;
  margin: 0 auto;
  padding-bottom: calc(92px + env(safe-area-inset-bottom));
}

.editor-section {
  overflow: hidden;
}

.editor-section h1 {
  margin: 0;
  padding: 16px;
  border-bottom: 1px solid var(--zy-color-line);
  color: var(--zy-color-ink);
  font-size: 17px;
}

.platform-field {
  display: grid;
  gap: 12px;
  padding: 14px 16px 18px;
}

.platform-field > span {
  color: var(--zy-color-ink);
  font-size: 14px;
  font-weight: 600;
}

.duration-check {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 12px 14px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
  font-size: 12px;
}

.duration-check.warning {
  background: var(--zy-color-warning-soft);
  color: var(--zy-color-warning);
}

.duration-check p {
  flex-basis: 100%;
  margin: 0;
}

.scene-section {
  display: grid;
  gap: 12px;
}

.scene-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.scene-heading > div > span {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.scene-row {
  overflow: hidden;
}

.scene-row header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 52px;
  padding: 8px 8px 8px 16px;
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface-2);
}

.scene-row header > span {
  color: var(--zy-color-ink);
  font-size: 14px;
  font-weight: 650;
}

.scene-row header button {
  width: 44px;
  height: 44px;
  border: 0;
  border-radius: var(--zy-radius-sm);
  background: transparent;
  color: var(--zy-color-text);
  font-size: 18px;
}

.scene-row header button:disabled {
  color: var(--zy-color-placeholder);
  opacity: 0.56;
}

.scene-row header button.danger {
  color: var(--zy-color-danger);
}

.editor-actions {
  position: fixed;
  z-index: 30;
  right: 0;
  bottom: 0;
  left: 0;
  display: grid;
  grid-template-columns: 1fr 1.4fr;
  gap: 12px;
  padding: 12px var(--zy-space-page) max(12px, env(safe-area-inset-bottom));
  border-top: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface);
  box-shadow: 0 -8px 24px rgba(16, 38, 56, 0.08);
}
</style>
