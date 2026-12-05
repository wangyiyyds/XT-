<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  Capabilities,
  KnowledgeBaseSummary,
  KnowledgeUsage,
  Topic,
  TopicCandidate,
} from "@/types/api";

const route = useRoute();
const router = useRouter();
const rawInput = ref("");
const topic = ref<Topic | null>(null);
const candidates = ref<TopicCandidate[]>([]);
const selectedIndex = ref(0);
const editableTitle = ref("");
const loading = ref(false);
const saving = ref(false);
const capabilities = ref<Capabilities | null>(null);
const knowledgeBases = ref<KnowledgeBaseSummary[]>([]);
const selectedKnowledgeBaseIds = ref<number[]>([]);
const knowledgeLoading = ref(true);
const directions = ["互联网热点", "科技前沿", "知识科普", "品牌故事", "本地生活"];

const canGenerate = computed(() => rawInput.value.trim().length >= 2 && !loading.value);
const topicKnowledgeUsage = computed(
  () => topic.value?.knowledge_usage_json as KnowledgeUsage | undefined,
);

onMounted(async () => {
  if (typeof route.query.prompt === "string") rawInput.value = route.query.prompt;
  try {
    const [capabilitiesResponse, knowledgeResponse] = await Promise.all([
      api.get<Capabilities>("/system/capabilities"),
      api.get<{ items: KnowledgeBaseSummary[]; total: number }>("/knowledge-bases"),
    ]);
    capabilities.value = capabilitiesResponse.data;
    knowledgeBases.value = knowledgeResponse.data.items.filter(
      (item) => item.status === "active",
    );
  } catch {
    capabilities.value = null;
    knowledgeBases.value = [];
  } finally {
    knowledgeLoading.value = false;
  }
});

function chooseDirection(direction: string) {
  rawInput.value = rawInput.value
    ? `${rawInput.value.trim()}，方向：${direction}`
    : `围绕${direction}策划一条短视频`;
}

function toggleKnowledgeBase(item: KnowledgeBaseSummary) {
  if (!item.is_selectable) return;
  const index = selectedKnowledgeBaseIds.value.indexOf(item.id);
  if (index >= 0) {
    selectedKnowledgeBaseIds.value.splice(index, 1);
    return;
  }
  selectedKnowledgeBaseIds.value.push(item.id);
}

function availabilityText(item: KnowledgeBaseSummary) {
  if (item.availability_status === "ready") {
    return `${item.ready_document_count} 份可用资料`;
  }
  if (item.availability_status === "partially_ready") {
    return `仅引用 ${item.ready_document_count} 份已就绪资料`;
  }
  if (item.availability_status === "processing") return "资料处理中";
  if (item.availability_status === "failed") return "资料处理失败";
  return "空库 · 添加资料后可选";
}

async function generate() {
  if (!canGenerate.value) return;
  loading.value = true;
  try {
    topic.value = (
      await api.post<Topic>("/topics", {
        raw_input: rawInput.value.trim(),
        source: "manual",
        knowledge_base_ids: selectedKnowledgeBaseIds.value,
      })
    ).data;
    candidates.value = topic.value.candidates_json;
    selectedIndex.value = 0;
    editableTitle.value = candidates.value[0]?.title || topic.value.title;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "选题建议生成失败") });
  } finally {
    loading.value = false;
  }
}

function selectCandidate(index: number) {
  selectedIndex.value = index;
  editableTitle.value = candidates.value[index]?.title || "";
}

async function continueToChat() {
  if (!topic.value || editableTitle.value.trim().length < 2) return;
  saving.value = true;
  try {
    await api.patch(`/topics/${topic.value.id}`, { title: editableTitle.value.trim() });
    await router.push(`/content/topics/${topic.value.id}/chat`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "选题保存失败") });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ZyTopBar title="创建选题" />
  <main class="page page--detail topic-create">
    <section v-if="!topic" class="topic-input">
      <header>
        <span>选题站</span>
        <h1>这条内容想讲什么？</h1>
        <p>说明目标、受众或产品背景，AI 会给出 3–5 个可编辑方向。</p>
      </header>

      <div v-if="capabilities?.llm.mode === 'demo'" class="mode-notice">
        <van-icon name="warning-o" />
        <span>本地演示模式仅验证交互和数据结构，不代表正式 AI 生成质量。</span>
      </div>

      <section class="composer surface">
        <textarea
          v-model="rawInput"
          rows="6"
          maxlength="2000"
          placeholder="例如：为本地餐饮品牌策划一条夏季新品短视频，面向 25–35 岁上班族"
          aria-label="创作意图"
        />
        <div class="composer__meta">
          <span>{{ rawInput.length }}/2000</span>
          <span>内容不会自动发布</span>
        </div>
      </section>

      <section class="knowledge-selector surface">
        <header>
          <div>
            <h2>引用私有知识库（可选）</h2>
            <p>
              {{
                selectedKnowledgeBaseIds.length
                  ? `已选 ${selectedKnowledgeBaseIds.length} 个，实际引用以生成结果为准`
                  : "未选择"
              }}
            </p>
          </div>
          <button type="button" @click="router.push('/profile/knowledge-bases')">
            管理知识库
            <van-icon name="arrow" />
          </button>
        </header>
        <van-skeleton v-if="knowledgeLoading" :row="2" />
        <div v-else-if="knowledgeBases.length" class="knowledge-options">
          <button
            v-for="item in knowledgeBases"
            :key="item.id"
            type="button"
            :class="{ selected: selectedKnowledgeBaseIds.includes(item.id) }"
            :aria-pressed="selectedKnowledgeBaseIds.includes(item.id)"
            :aria-disabled="!item.is_selectable"
            :disabled="!item.is_selectable"
            @click="toggleKnowledgeBase(item)"
          >
            <van-icon
              :name="
                selectedKnowledgeBaseIds.includes(item.id) ? 'success' : 'circle'
              "
            />
            <span>
              <strong>{{ item.name }}</strong>
              <small>{{ availabilityText(item) }} · {{ item.total_chars }} 字</small>
            </span>
          </button>
        </div>
        <div v-else class="knowledge-empty">
          <span>尚未创建知识库，本次将仅按输入内容生成。</span>
          <button type="button" @click="router.push('/profile/knowledge-bases')">
            去创建
          </button>
        </div>
      </section>

      <section class="direction-section">
        <h2>常用方向</h2>
        <div>
          <button
            v-for="direction in directions"
            :key="direction"
            type="button"
            @click="chooseDirection(direction)"
          >
            {{ direction }}
          </button>
        </div>
        <p>这些是创作方向，不是实时热榜。热点 API 未接入前不会伪装成当日数据。</p>
      </section>

      <van-button
        type="primary"
        block
        round
        :loading="loading"
        loading-text="正在生成选题"
        :disabled="!canGenerate"
        @click="generate"
      >
        生成选题建议
      </van-button>
    </section>

    <section v-else class="candidate-section">
      <header>
        <span>选题建议</span>
        <h1>选择一个切入角度</h1>
        <p>选择后仍可修改标题，再进入对话式文案。</p>
      </header>

      <aside v-if="topicKnowledgeUsage?.selected_base_count" class="knowledge-used">
        <van-icon name="records-o" />
        <span>
          本次选题已选择 {{ topicKnowledgeUsage.selected_base_count }} 个知识库，实际送入
          {{ topicKnowledgeUsage.used_fragment_count }} 个片段
        </span>
      </aside>

      <div class="candidate-list">
        <button
          v-for="(candidate, index) in candidates"
          :key="candidate.title"
          type="button"
          class="candidate-row surface"
          :class="{ selected: selectedIndex === index }"
          :aria-pressed="selectedIndex === index"
          @click="selectCandidate(index)"
        >
          <span>{{ index + 1 }}</span>
          <span>
            <strong>{{ candidate.title }}</strong>
            <small>{{ candidate.angle }}</small>
          </span>
          <van-icon :name="selectedIndex === index ? 'success' : 'circle'" />
        </button>
      </div>

      <van-field
        v-model="editableTitle"
        label="选题标题"
        type="textarea"
        rows="2"
        autosize
        maxlength="200"
        show-word-limit
        class="title-editor surface"
      />

      <div class="button-row">
        <van-button plain round @click="topic = null">重新输入</van-button>
        <van-button
          type="primary"
          round
          :loading="saving"
          :disabled="editableTitle.trim().length < 2"
          @click="continueToChat"
        >
          进入文案生成
        </van-button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.topic-create {
  max-width: 720px;
  margin: 0 auto;
}

.topic-input,
.candidate-section {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

header > span {
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 700;
}

header h1 {
  margin: 3px 0 0;
  color: var(--zy-color-ink);
  font-size: 24px;
  line-height: 32px;
  letter-spacing: -0.02em;
}

header p {
  margin: 8px 0 0;
  color: var(--zy-color-muted);
  line-height: 22px;
}

.composer {
  overflow: hidden;
}

.composer textarea {
  width: 100%;
  min-height: 156px;
  padding: 16px;
  resize: vertical;
  border: 0;
  outline: 0;
  color: var(--zy-color-ink);
  font-size: 16px;
  line-height: 25px;
}

.composer__meta {
  display: flex;
  justify-content: space-between;
  padding: 9px 14px;
  border-top: 1px solid var(--zy-color-line);
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 11px;
}

.knowledge-selector {
  display: grid;
  gap: 12px;
  padding: 14px;
}

.knowledge-selector > header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.knowledge-selector h2 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 14px;
}

.knowledge-selector header p {
  margin: 3px 0 0;
  font-size: 11px;
  line-height: 17px;
}

.knowledge-selector header > button {
  display: flex;
  gap: 3px;
  align-items: center;
  min-height: 44px;
  padding: 0 2px 0 12px;
  border: 0;
  background: transparent;
  color: var(--zy-color-brand);
  font-size: 12px;
}

.knowledge-options {
  display: grid;
  gap: 8px;
}

.knowledge-options > button {
  display: grid;
  grid-template-columns: 22px 1fr;
  gap: 9px;
  align-items: center;
  min-height: 58px;
  padding: 9px 11px;
  border: 1px solid var(--zy-color-line);
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-surface);
  color: inherit;
  text-align: left;
}

.knowledge-options > button > .van-icon {
  color: var(--zy-color-placeholder);
  font-size: 18px;
}

.knowledge-options > button.selected {
  border-color: var(--zy-color-brand);
  background: var(--zy-color-brand-soft);
}

.knowledge-options > button.selected > .van-icon {
  color: var(--zy-color-brand);
}

.knowledge-options > button:disabled {
  cursor: not-allowed;
  opacity: 0.62;
}

.knowledge-options strong,
.knowledge-options small {
  display: block;
}

.knowledge-options strong {
  color: var(--zy-color-ink);
  font-size: 13px;
}

.knowledge-options small {
  margin-top: 2px;
  color: var(--zy-color-muted);
  font-size: 10px;
}

.knowledge-empty {
  display: flex;
  gap: 10px;
  justify-content: space-between;
  align-items: center;
  min-height: 54px;
  padding: 9px 11px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-surface-2);
}

.knowledge-empty span {
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.knowledge-empty button {
  flex: 0 0 auto;
  min-height: 44px;
  padding: 0 10px;
  border: 0;
  background: transparent;
  color: var(--zy-color-brand);
  font-weight: 600;
}

.knowledge-used {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 11px 13px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 11px;
  line-height: 18px;
}

.direction-section h2 {
  margin: 0 0 10px;
  color: var(--zy-color-ink);
  font-size: 14px;
}

.direction-section > div {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.direction-section button {
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid var(--zy-color-line);
  border-radius: 999px;
  background: var(--zy-color-surface);
  color: var(--zy-color-text);
}

.direction-section p {
  margin: 10px 0 0;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.candidate-list {
  display: grid;
  gap: 10px;
}

.candidate-row {
  display: grid;
  grid-template-columns: 28px 1fr 22px;
  gap: 12px;
  align-items: flex-start;
  width: 100%;
  min-height: 92px;
  padding: 14px;
  color: inherit;
  text-align: left;
}

.candidate-row > span:first-child {
  display: grid;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 12px;
  font-weight: 700;
  place-items: center;
}

.candidate-row strong,
.candidate-row small {
  display: block;
}

.candidate-row strong {
  color: var(--zy-color-ink);
  font-size: 14px;
  line-height: 22px;
}

.candidate-row small {
  margin-top: 4px;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 19px;
}

.candidate-row > .van-icon {
  margin-top: 4px;
  color: var(--zy-color-line);
  font-size: 18px;
}

.candidate-row.selected {
  border-color: var(--zy-color-brand);
  background: var(--zy-color-brand-soft);
}

.candidate-row.selected > span:first-child {
  background: var(--zy-color-brand);
  color: #fff;
}

.candidate-row.selected > .van-icon {
  color: var(--zy-color-brand);
}

.title-editor {
  overflow: hidden;
}
</style>
