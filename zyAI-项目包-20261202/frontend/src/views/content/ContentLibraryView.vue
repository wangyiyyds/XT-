<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import type {
  ChatMessage,
  Conversation,
  ListResponse,
  PerformanceFormula,
  ScriptRecord,
  Topic,
  TopicPerformance,
} from "@/types/api";

interface CopyOption {
  key: string;
  conversationId: number;
  messageIndex: number;
  content: string;
  label: string;
}

const router = useRouter();
const route = useRoute();
const activeTab = ref(0);
const topics = ref<Topic[]>([]);
const scripts = ref<ScriptRecord[]>([]);
const performanceFormula = ref<PerformanceFormula | null>(null);
const loading = ref(true);
const performanceOpen = ref(false);
const performanceLoading = ref(false);
const performanceSaving = ref(false);
let performanceLoadRequest = 0;
const selectedTopic = ref<Topic | null>(null);
const copyOptions = ref<CopyOption[]>([]);
const selectedCopyKey = ref("");
const metrics = ref({
  view_count: "0",
  share_count: "0",
  like_count: "0",
  comment_count: "0",
  private_message_count: "0",
});

const selectedCopy = computed(
  () => copyOptions.value.find((item) => item.key === selectedCopyKey.value) || null,
);

function metricValue(value: string) {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? Math.floor(parsed) : 0;
}

const calculatedScoreX10 = computed(
  () => {
    const weights = performanceFormula.value?.weights;
    if (!weights) return 0;
    const numerator =
      metricValue(metrics.value.view_count) * weights.view
      + metricValue(metrics.value.share_count) * weights.share
      + metricValue(metrics.value.like_count) * weights.like
      + metricValue(metrics.value.comment_count) * weights.comment
      + metricValue(metrics.value.private_message_count) * weights.private_message;
    return Math.round(numerator / 10);
  },
);
const calculatedScore = computed(() => calculatedScoreX10.value / 10);
const totalScoreThreshold = computed(
  () => performanceFormula.value?.total_score_threshold ?? 0,
);
const calculatedMetricsQualified = computed(() => {
  const thresholds = performanceFormula.value?.thresholds;
  if (!thresholds) return false;
  return metricValue(metrics.value.view_count) >= thresholds.view
    && metricValue(metrics.value.share_count) >= thresholds.share
    && metricValue(metrics.value.like_count) >= thresholds.like
    && metricValue(metrics.value.comment_count) >= thresholds.comment
    && metricValue(metrics.value.private_message_count) >= thresholds.private_message;
});
const calculatedScoreQualified = computed(() => Boolean(
  performanceFormula.value
  && calculatedScore.value >= totalScoreThreshold.value,
));
const calculatedQualified = computed(
  () => calculatedMetricsQualified.value || calculatedScoreQualified.value,
);
const formulaDescription = computed(() => {
  const weights = performanceFormula.value?.weights;
  if (!weights) return "评分配置加载中";
  return `播放 ${weights.view}% + 转发 ${weights.share}% + 点赞 ${weights.like}% + 评论 ${weights.comment}% + 私信 ${weights.private_message}%`;
});
const qualificationMessage = computed(() => {
  if (!performanceFormula.value) return "评分配置加载失败，暂时无法保存";
  if (!calculatedQualified.value) return "五项最低值或加权总分满足任一条件即可达标";
  if (!performanceFormula.value.auto_import_enabled) return "内容已达标，自动入库当前已关闭";
  if (calculatedMetricsQualified.value && calculatedScoreQualified.value) {
    return "五项最低值和加权总分均已达标，保存后自动入库";
  }
  return calculatedMetricsQualified.value
    ? "五项最低值已达标，保存后自动加入高频文案知识库"
    : "加权总分已达标，保存后自动加入高频文案知识库";
});
const canSavePerformance = computed(
  () => Boolean(
    selectedTopic.value
    && selectedCopy.value
    && performanceFormula.value
    && !performanceSaving.value,
  ),
);

async function load() {
  loading.value = true;
  try {
    const [topicResponse, scriptResponse] = await Promise.all([
      api.get<ListResponse<Topic>>("/topics"),
      api.get<ListResponse<ScriptRecord>>("/scripts"),
    ]);
    topics.value = topicResponse.data.items;
    scripts.value = scriptResponse.data.items;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "内容列表加载失败") });
  } finally {
    loading.value = false;
  }
}

async function loadPerformanceFormula() {
  try {
    const { data } = await api.get<PerformanceFormula>("/system/performance-formula");
    performanceFormula.value = data;
  } catch (error) {
    performanceFormula.value = null;
    showToast({ type: "fail", message: errorMessage(error, "评分配置加载失败") });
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

function formatScore(value: number) {
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 }).format(value);
}

function compactScore(value: number) {
  if (value < 10_000) return formatScore(value);
  const compact = value / 10_000;
  return `${compact.toFixed(compact >= 10 ? 0 : 1).replace(/\.0$/, "")}万`;
}

function digitsOnly(value: string) {
  return value.replace(/\D/g, "").replace(/^0+(?=\d)/, "").slice(0, 11) || "0";
}

function readableCopy(message: ChatMessage) {
  const content = String(message.content || "").trim();
  if (message.generation_type !== "script") return content;
  try {
    const plan = JSON.parse(content) as { title?: string; scenes?: Array<{ narration?: string }> };
    const lines = [plan.title, ...(plan.scenes || []).map((scene) => scene.narration)]
      .map((item) => String(item || "").trim())
      .filter(Boolean);
    return lines.join("\n\n") || content;
  } catch {
    return content;
  }
}

function setMetricForm(performance?: TopicPerformance | null) {
  metrics.value = {
    view_count: String(performance?.view_count ?? 0),
    share_count: String(performance?.share_count ?? 0),
    like_count: String(performance?.like_count ?? 0),
    comment_count: String(performance?.comment_count ?? 0),
    private_message_count: String(performance?.private_message_count ?? 0),
  };
}

function metricReached(metric: keyof PerformanceFormula["thresholds"], value: string) {
  const threshold = performanceFormula.value?.thresholds[metric];
  return threshold != null && metricValue(value) >= threshold;
}

async function openPerformance(topic: Topic) {
  const requestId = ++performanceLoadRequest;
  selectedTopic.value = topic;
  setMetricForm(topic.performance);
  copyOptions.value = [];
  selectedCopyKey.value = "";
  performanceOpen.value = true;
  performanceLoading.value = true;
  try {
    const { data } = await api.get<Conversation[]>(`/topics/${topic.id}/conversations`);
    if (requestId !== performanceLoadRequest || selectedTopic.value !== topic) return;
    const options: CopyOption[] = [];
    for (const conversation of data) {
      const messages = conversation.messages_json || [];
      for (let index = messages.length - 1; index >= 0; index -= 1) {
        const message = messages[index];
        if (message?.role !== "assistant") continue;
        const content = readableCopy(message);
        if (content.length < 2) continue;
        options.push({
          key: `${conversation.id}:${index}`,
          conversationId: conversation.id,
          messageIndex: index,
          content,
          label: "",
        });
      }
    }
    copyOptions.value = options.map((item, index) => ({
      ...item,
      label: index === 0 ? "最新版文案" : `较早版本 ${index}`,
    }));
    const savedKey = topic.performance?.conversation_id != null
      ? `${topic.performance.conversation_id}:${topic.performance.message_index}`
      : "";
    selectedCopyKey.value = copyOptions.value.some((item) => item.key === savedKey)
      ? savedKey
      : copyOptions.value[0]?.key || "";
  } catch (error) {
    if (requestId !== performanceLoadRequest || selectedTopic.value !== topic) return;
    showToast({ type: "fail", message: errorMessage(error, "文案版本加载失败") });
  } finally {
    if (requestId === performanceLoadRequest && selectedTopic.value === topic) {
      performanceLoading.value = false;
    }
  }
}

async function savePerformance() {
  const topic = selectedTopic.value;
  const copy = selectedCopy.value;
  if (!topic || !copy || performanceSaving.value) return;
  performanceSaving.value = true;
  try {
    const { data } = await api.put<TopicPerformance>(
      `/topics/${topic.id}/performance`,
      {
        view_count: metricValue(metrics.value.view_count),
        share_count: metricValue(metrics.value.share_count),
        like_count: metricValue(metrics.value.like_count),
        comment_count: metricValue(metrics.value.comment_count),
        private_message_count: metricValue(metrics.value.private_message_count),
        conversation_id: copy.conversationId,
        message_index: copy.messageIndex,
      },
    );
    topic.performance = data;
    if (selectedTopic.value === topic) performanceOpen.value = false;
    if (data.knowledge_status === "imported") {
      showToast({ type: "success", message: "数据已保存，文案已加入高频文案知识库" });
    } else if (data.knowledge_status === "pending_base") {
      showToast({ type: "fail", message: "数据已保存，请先配置高频文案知识库" });
    } else {
      showToast({ type: "success", message: "内容表现数据已保存" });
    }
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "数据保存失败") });
  } finally {
    performanceSaving.value = false;
  }
}

onMounted(() => {
  activeTab.value = String(route.query.tab || "") === "script" ? 1 : 0;
  load();
  loadPerformanceFormula();
});
</script>

<template>
  <main class="page content-page">
    <header class="content-header">
      <div>
        <p>管理创作内容与视频脚本</p>
        <h1 class="page-title">内容库</h1>
      </div>
      <van-button type="primary" size="small" round icon="plus" @click="router.push('/content/topics/new')">
        新建
      </van-button>
    </header>

    <van-tabs v-model:active="activeTab" color="var(--zy-color-brand)" title-active-color="var(--zy-color-ink)" sticky>
      <van-tab title="内容">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="topics.length" class="content-list surface">
          <article v-for="topic in topics" :key="topic.id" class="content-row">
            <RouterLink :to="`/content/topics/${topic.id}/chat`" class="content-row__main">
              <span class="content-row__stage">内容</span>
              <div class="content-row__copy">
                <strong>{{ topic.title }}</strong>
                <p>{{ topic.raw_input }}</p>
                <small>{{ formatTime(topic.updated_at) }} · {{ topic.candidates_json.length }} 个候选</small>
              </div>
              <van-icon name="arrow" />
            </RouterLink>
            <div class="content-row__action">
              <small v-if="topic.performance">
                得分 {{ compactScore(topic.performance.weighted_score) }}
              </small>
              <button type="button" @click="openPerformance(topic)">
                {{ topic.performance ? "更新数据" : "填写数据" }}
              </button>
              <span v-if="topic.performance?.knowledge_status === 'imported'">已入库</span>
            </div>
          </article>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState
            title="还没有内容"
            description="输入一句创作意图，生成第一组内容建议。"
            action-label="创建内容"
            icon="cluster-o"
            @action="router.push('/content/topics/new')"
          />
        </div>
      </van-tab>

      <!-- <van-tab title="脚本">
        <van-skeleton v-if="loading" :row="5" class="tab-loading" />
        <div v-else-if="scripts.length" class="content-list surface">
          <RouterLink v-for="script in scripts" :key="script.id" :to="`/content/scripts/${script.id}/edit`" class="content-row">
            <span class="content-row__stage" :class="{ confirmed: script.status === 'confirmed' }">
              {{ script.status === "confirmed" ? "已确认" : "草稿" }}
            </span>
            <div>
              <strong>{{ script.title }}</strong>
              <p>{{ script.total_duration }} 秒 · {{ script.content_json.scenes.length }} 个段落</p>
              <small>版本 {{ script.version }} · {{ formatTime(script.created_at) }}</small>
            </div>
            <van-icon name="arrow" />
          </RouterLink>
        </div>
        <div v-else class="surface empty-wrap">
          <ZyEmptyState title="还没有脚本" description="打开一条内容，在对话中创作视频口播脚本。" action-label="查看内容" @action="activeTab = 0" />
        </div>
      </van-tab> -->
    </van-tabs>
  </main>

  <van-popup v-model:show="performanceOpen" position="bottom" round>
    <section class="performance-sheet">
      <header>
        <div>
          <span>内容表现</span>
          <h2>{{ selectedTopic?.title || "填写数据" }}</h2>
        </div>
        <button type="button" aria-label="关闭" @click="performanceOpen = false">×</button>
      </header>

      <van-skeleton v-if="performanceLoading" :row="6" />
      <form v-else @submit.prevent="savePerformance">
        <div class="metric-fields surface-inset">
          <van-field v-model="metrics.view_count" type="digit" label="播放量" :formatter="digitsOnly" />
          <van-field v-model="metrics.share_count" type="digit" label="转发量" :formatter="digitsOnly" />
          <van-field v-model="metrics.like_count" type="digit" label="点赞量" :formatter="digitsOnly" />
          <van-field v-model="metrics.comment_count" type="digit" label="评论量" :formatter="digitsOnly" />
          <van-field v-model="metrics.private_message_count" type="digit" label="私信量" :formatter="digitsOnly" />
        </div>

        <div v-if="performanceFormula" class="threshold-grid">
          <span :class="{ reached: metricReached('view', metrics.view_count) }">播放 ≥ {{ performanceFormula.thresholds.view }}</span>
          <span :class="{ reached: metricReached('share', metrics.share_count) }">转发 ≥ {{ performanceFormula.thresholds.share }}</span>
          <span :class="{ reached: metricReached('like', metrics.like_count) }">点赞 ≥ {{ performanceFormula.thresholds.like }}</span>
          <span :class="{ reached: metricReached('comment', metrics.comment_count) }">评论 ≥ {{ performanceFormula.thresholds.comment }}</span>
          <span :class="{ reached: metricReached('private_message', metrics.private_message_count) }">私信 ≥ {{ performanceFormula.thresholds.private_message }}</span>
        </div>

        <div class="copy-picker">
          <label for="published-copy">实际发布文案</label>
          <select id="published-copy" v-model="selectedCopyKey" :disabled="!copyOptions.length">
            <option v-if="!copyOptions.length" value="">暂无可选择的 AI 文案</option>
            <option v-for="item in copyOptions" :key="item.key" :value="item.key">
              {{ item.label }}
            </option>
          </select>
          <p v-if="selectedCopy" class="copy-preview">{{ selectedCopy.content }}</p>
          <p v-else class="copy-empty">请先进入内容并生成一版文案。</p>
        </div>

        <div class="score-card" :class="{ qualified: calculatedQualified }">
          <div class="score-summary">
            <span>加权总分</span>
            <strong>{{ formatScore(calculatedScore) }}</strong>
          </div>
          <div class="qualification-status">
            <span :class="{ reached: calculatedMetricsQualified }">五项最低值：{{ calculatedMetricsQualified ? "已满足" : "未满足" }}</span>
            <span :class="{ reached: calculatedScoreQualified }">总分最低值 ≥ {{ formatScore(totalScoreThreshold) }}：{{ calculatedScoreQualified ? "已满足" : "未满足" }}</span>
          </div>
          <p>{{ qualificationMessage }}</p>
          <small>{{ formulaDescription }}</small>
        </div>

        <van-button
          block
          round
          type="primary"
          native-type="submit"
          :loading="performanceSaving"
          :disabled="!canSavePerformance"
        >
          保存数据
        </van-button>
      </form>
    </section>
  </van-popup>
</template>

<style scoped>
.content-page { padding-right: 0; padding-left: 0; }
.content-header, .content-list, .empty-wrap, .tab-loading { margin-right: var(--zy-space-page); margin-left: var(--zy-space-page); }
.content-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; padding-top: env(safe-area-inset-top); }
.content-header p { margin: 0 0 2px; color: var(--zy-color-muted); font-size: 12px; }
.content-list { margin-top: 16px; overflow: hidden; }
.content-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: stretch; border-bottom: 1px solid var(--zy-color-line); }
.content-row:last-child { border-bottom: 0; }
.content-row__main { display: grid; grid-template-columns: auto minmax(0, 1fr) 20px; gap: 12px; align-items: center; min-width: 0; padding: 16px 8px 16px 16px; color: inherit; }
.content-row__stage { padding: 4px 8px; border-radius: 999px; background: var(--zy-color-brand-soft); color: var(--zy-color-brand); font-size: 11px; }
.content-row__copy { min-width: 0; }
.content-row__copy strong, .content-row__copy p, .content-row__copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.content-row__copy p { margin: 5px 0; color: var(--zy-color-muted); font-size: 13px; }
.content-row__copy small { color: var(--zy-color-muted); font-size: 11px; }
.content-row__action { display: flex; flex-direction: column; gap: 5px; align-items: flex-end; justify-content: center; min-width: 74px; padding: 12px 12px 12px 4px; }
.content-row__action button { padding: 7px 10px; border: 1px solid var(--zy-color-brand); border-radius: 999px; background: #fff; color: var(--zy-color-brand); font-size: 12px; white-space: nowrap; }
.content-row__action small { color: var(--zy-color-ink); font-size: 10px; }
.content-row__action span { color: var(--zy-color-success); font-size: 10px; }
.empty-wrap, .tab-loading { margin-top: 16px; }
.performance-sheet { box-sizing: border-box; display: grid; gap: 16px; width: min(100%, 680px); max-height: 88vh; padding: 20px 18px calc(20px + env(safe-area-inset-bottom)); margin: 0 auto; overflow-y: auto; }
.performance-sheet > header { display: flex; align-items: flex-start; justify-content: space-between; }
.performance-sheet > header span { color: var(--zy-color-brand); font-size: 11px; font-weight: 700; }
.performance-sheet h2 { margin: 4px 0 0; font-size: 19px; }
.performance-sheet > header button { border: 0; background: transparent; color: var(--zy-color-muted); font-size: 28px; line-height: 24px; }
.performance-sheet form { display: grid; gap: 16px; }
.surface-inset { overflow: hidden; border: 1px solid var(--zy-color-line); border-radius: 12px; }
.threshold-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
.threshold-grid span { padding: 7px 9px; border-radius: 8px; background: var(--zy-color-bg); color: var(--zy-color-muted); font-size: 11px; }
.threshold-grid span.reached { background: var(--zy-color-success-soft); color: var(--zy-color-success); }
.copy-picker { display: grid; gap: 8px; }
.copy-picker label { font-size: 13px; font-weight: 700; }
.copy-picker select { width: 100%; padding: 12px; border: 1px solid var(--zy-color-line); border-radius: 10px; background: #fff; color: var(--zy-color-ink); font: inherit; }
.copy-preview { display: -webkit-box; max-height: 92px; margin: 0; overflow: hidden; color: var(--zy-color-muted); font-size: 12px; line-height: 19px; -webkit-box-orient: vertical; -webkit-line-clamp: 4; }
.copy-empty { margin: 0; color: var(--zy-color-danger); font-size: 12px; }
.score-card { padding: 14px; border-radius: 12px; background: var(--zy-color-bg); }
.score-card.qualified { background: var(--zy-color-success-soft); }
.score-summary { display: flex; align-items: baseline; justify-content: space-between; }
.score-card span { color: var(--zy-color-muted); font-size: 12px; }
.score-card strong { font-size: 26px; }
.qualification-status { display: grid; gap: 5px; margin-top: 9px; }
.qualification-status span { font-size: 11px; }
.qualification-status span.reached { color: var(--zy-color-success); font-weight: 700; }
.score-card p { margin: 7px 0 3px; font-size: 12px; }
.score-card small { color: var(--zy-color-muted); font-size: 10px; }
@media (max-width: 420px) {
  .content-row__main { grid-template-columns: minmax(0, 1fr) 18px; gap: 8px; }
  .content-row__stage { display: none; }
  .content-row__action { min-width: 68px; padding-right: 8px; }
  .content-row__action button { padding: 7px 8px; }
}
</style>
