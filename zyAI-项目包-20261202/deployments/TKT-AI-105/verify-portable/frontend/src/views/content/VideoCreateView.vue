<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  Capabilities,
  ListResponse,
  ScriptRecord,
  VideoProviderCapability,
  VideoProviderId,
  VideoQuote,
  VideoTask,
} from "@/types/api";

const route = useRoute();
const router = useRouter();
const scriptId = Number(route.params.id);
const script = ref<ScriptRecord | null>(null);
const capabilities = ref<Capabilities | null>(null);
const selectedProviderId = ref<VideoProviderId | null>(null);
const voiceType = ref("female_warm");
const aspectRatio = ref<"9:16" | "16:9">("9:16");
const duration = ref(5);
const loading = ref(true);
const submitting = ref(false);
const quoteLoading = ref(false);
const quote = ref<VideoQuote | null>(null);
const showPaymentSheet = ref(false);
const paymentAgreed = ref(false);

const providers = computed(() => capabilities.value?.video.providers || []);
const selectedProvider = computed<VideoProviderCapability | undefined>(() =>
  providers.value.find((item) => item.id === selectedProviderId.value),
);
const selectedMissing = computed(() => selectedProvider.value?.missing.join("、") || "");
const isClassic = computed(() => selectedProviderId.value === "classic");
const quotedAmount = computed(() => {
  if (quote.value?.amount_minor == null || !quote.value.currency) return null;
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: quote.value.currency,
  }).format(quote.value.amount_minor / 100);
});
const quoteExpired = computed(
  () => !quote.value || new Date(quote.value.expires_at).getTime() <= Date.now(),
);
const canSubmit = computed(() => {
  if (!selectedProvider.value || selectedProvider.value.state !== "available") return false;
  if (isClassic.value) return !submitting.value;
  return Boolean(quote.value?.quote_token) && !quoteExpired.value && !submitting.value;
});

async function selectProvider(provider: VideoProviderCapability) {
  if (provider.state !== "available") return;
  selectedProviderId.value = provider.id;
  aspectRatio.value = provider.aspect_ratios[0] || "9:16";
  duration.value = provider.durations[0] || 5;
  quote.value = null;
  paymentAgreed.value = false;
  if (provider.mode === "ai_clip") await refreshQuote();
}

async function refreshQuote() {
  if (!selectedProvider.value || isClassic.value) {
    quote.value = null;
    return;
  }
  quoteLoading.value = true;
  quote.value = null;
  paymentAgreed.value = false;
  try {
    quote.value = (
      await api.post<VideoQuote>("/video-tasks/quote", {
        video_provider: selectedProvider.value.id,
        aspect_ratio: aspectRatio.value,
        duration: duration.value,
      })
    ).data;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "付费报价获取失败") });
  } finally {
    quoteLoading.value = false;
  }
}

async function setDuration(value: number) {
  duration.value = value;
  await refreshQuote();
}

async function load() {
  loading.value = true;
  try {
    const [scriptResponse, capabilityResponse, tasksResponse] = await Promise.all([
      api.get<ScriptRecord>(`/scripts/${scriptId}`),
      api.get<Capabilities>("/system/capabilities"),
      api.get<ListResponse<VideoTask>>("/video-tasks"),
    ]);
    script.value = scriptResponse.data;
    capabilities.value = capabilityResponse.data;
    const existing = tasksResponse.data.items.find(
      (task) => task.script_id === scriptId && task.status !== "failed",
    );
    if (existing) await router.replace(`/content/videos/${existing.id}`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "视频配置加载失败") });
  } finally {
    loading.value = false;
  }
}

async function createTask() {
  if (!selectedProvider.value?.configured) {
    showToast("所选模型还未完成密钥配置");
    return;
  }
  submitting.value = true;
  try {
    const response = await api.post<VideoTask>("/video-tasks", {
      script_id: scriptId,
      voice_type: voiceType.value,
      video_provider: selectedProviderId.value,
      aspect_ratio: aspectRatio.value,
      duration: isClassic.value ? null : duration.value,
      paid_confirmed: selectedProvider.value.requires_paid_confirmation,
      quote_token: isClassic.value ? null : quote.value?.quote_token,
    });
    await router.replace(`/content/videos/${response.data.id}`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "视频任务创建失败") });
  } finally {
    submitting.value = false;
  }
}

function prepareSubmit() {
  if (isClassic.value) {
    void createTask();
    return;
  }
  if (!quote.value?.quote_token || quoteExpired.value) {
    showToast("报价无效或已过期，请重新获取");
    void refreshQuote();
    return;
  }
  paymentAgreed.value = false;
  showPaymentSheet.value = true;
}

async function confirmPaidGeneration() {
  if (!paymentAgreed.value) return;
  showPaymentSheet.value = false;
  await createTask();
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="生成视频" />
  <main class="page page--detail video-create">
    <van-skeleton v-if="loading" :row="10" />
    <template v-else-if="script">
      <section class="route-summary surface">
        <span>已确认方案</span>
        <h1>{{ script.title }}</h1>
        <p>{{ script.total_duration }} 秒 · {{ script.content_json.scenes.length }} 个分镜</p>
      </section>

      <section class="model-panel surface" aria-labelledby="video-model-title">
        <div class="section-heading">
          <div>
            <span class="step-kicker">第 1 步</span>
            <h2 id="video-model-title" class="section-title">选择生成模型</h2>
            <p>先选模型，再核对画幅、时长和费用。</p>
          </div>
        </div>
        <div class="model-list" role="radiogroup" aria-label="视频生成模型">
          <button
            v-for="provider in providers"
            :key="provider.id"
            class="model-card"
            :class="{ 'model-card--active': provider.id === selectedProviderId }"
            type="button"
            role="radio"
            :aria-checked="provider.id === selectedProviderId"
            :aria-disabled="provider.state !== 'available'"
            :disabled="provider.state !== 'available'"
            @click="selectProvider(provider)"
          >
            <span class="model-card__top">
              <strong>{{ provider.label }}</strong>
              <span
                class="status-pill"
                :class="{
                  'status-pill--ready': provider.state === 'available',
                  'status-pill--preview': provider.is_preview,
                }"
              >
                {{
                  provider.state === "needs_configuration"
                    ? "待配置"
                    : provider.state === "reviewing"
                      ? "审核中"
                      : provider.state === "quota_insufficient"
                        ? "额度不足"
                        : provider.is_preview
                          ? "可用·预览版"
                          : "可使用"
                }}
              </span>
            </span>
            <span class="model-card__model">{{ provider.model }}</span>
            <span class="model-card__note">{{ provider.note }}</span>
          </button>
        </div>
        <p v-if="!selectedProvider" class="model-empty-hint">
          请主动选择一个状态为“可使用”的模型，系统不会替你默认提交。
        </p>
      </section>

      <CapabilityNotice
        v-if="selectedProvider && !selectedProvider.configured"
        :title="`${selectedProvider.label} 还不能提交`"
        :description="`程序入口已经接好；仍需配置 ${selectedMissing || '供应商密钥'}，完成后这里会自动变为可使用。`"
        tone="warning"
        action-label="查看配置状态"
        @action="router.push('/profile/accounts')"
      />

      <section v-if="selectedProvider && !isClassic" class="option-panel surface">
        <div class="section-heading">
          <div>
            <span class="step-kicker">第 2 步</span>
            <h2 class="section-title">设置短片规格</h2>
            <p>AI 模型生成单条短片，不会按长方案拆成多次付费请求。</p>
          </div>
        </div>
        <div class="option-group">
          <span>画幅</span>
          <van-radio-group v-model="aspectRatio" direction="horizontal" @change="refreshQuote">
            <van-radio
              v-for="ratio in selectedProvider?.aspect_ratios"
              :key="ratio"
              :name="ratio"
              shape="dot"
            >
              {{ ratio }}
            </van-radio>
          </van-radio-group>
        </div>
        <div class="option-group">
          <span>时长</span>
          <div class="chip-row">
            <button
              v-for="item in selectedProvider?.durations"
              :key="item"
              type="button"
              class="choice-chip"
              :class="{ 'choice-chip--active': duration === item }"
              @click="setDuration(item)"
            >
              {{ item }} 秒
            </button>
          </div>
        </div>
        <div class="billing-note">
          <strong>本次费用</strong>
          <span v-if="quoteLoading">正在获取服务端报价…</span>
          <span v-else-if="quotedAmount">{{ quotedAmount }} · {{ quote?.billing_note }}</span>
          <span v-else>暂不可估算，系统不会允许提交付费任务</span>
        </div>
      </section>

      <section v-else-if="selectedProvider" class="voice-panel surface">
        <div class="section-heading">
          <div>
            <span class="step-kicker">第 2 步</span>
            <h2 class="section-title">选择旁白音色</h2>
            <p>按完整分镜匹配素材、生成旁白和字幕，输出竖版长视频。</p>
          </div>
        </div>
        <van-radio-group v-model="voiceType">
          <van-cell-group :border="false">
            <van-cell title="温暖女声" label="亲和、自然，适合品牌与知识内容" clickable @click="voiceType = 'female_warm'">
              <template #right-icon><van-radio name="female_warm" /></template>
            </van-cell>
            <van-cell title="沉稳男声" label="稳重、有力量，适合商业与解读内容" clickable @click="voiceType = 'male_deep'">
              <template #right-icon><van-radio name="male_deep" /></template>
            </van-cell>
            <van-cell title="新闻播报" label="清晰、正式，适合资讯内容" clickable @click="voiceType = 'news_anchor'">
              <template #right-icon><van-radio name="news_anchor" /></template>
            </van-cell>
            <van-cell title="活力青年" label="轻快、有节奏，适合短视频口播" clickable @click="voiceType = 'lively_young'">
              <template #right-icon><van-radio name="lively_young" /></template>
            </van-cell>
          </van-cell-group>
        </van-radio-group>
      </section>

      <section v-if="selectedProvider" class="pipeline surface" aria-label="视频生成步骤">
        <h2 class="section-title">生成线路</h2>
        <ol v-if="isClassic">
          <li><span>1</span><div><strong>旁白生成</strong><p>按分镜合成语音</p></div></li>
          <li><span>2</span><div><strong>素材匹配</strong><p>按画面描述检索竖版素材</p></div></li>
          <li><span>3</span><div><strong>视频合成</strong><p>拼接画面、旁白与字幕</p></div></li>
          <li><span>4</span><div><strong>安全存储</strong><p>成片和封面写入 OSS</p></div></li>
        </ol>
        <ol v-else>
          <li><span>1</span><div><strong>确认付费</strong><p>只有用户确认后才提交一次请求</p></div></li>
          <li><span>2</span><div><strong>模型生成</strong><p>状态来自供应商真实任务</p></div></li>
          <li><span>3</span><div><strong>成片校验</strong><p>检查 MP4 并生成封面</p></div></li>
          <li><span>4</span><div><strong>安全存储</strong><p>及时转存，避免临时链接失效</p></div></li>
        </ol>
      </section>

      <van-button
        block
        round
        type="primary"
        :loading="submitting"
        :disabled="!canSubmit"
        @click="prepareSubmit"
      >
        {{
          !selectedProvider
            ? "请先选择模型"
            : !selectedProvider.configured
              ? "等待模型配置"
              : !isClassic && !quote?.quote_token
                ? "等待有效报价"
            : isClassic
              ? "创建完整视频任务"
              : `生成 ${duration} 秒 AI 短片`
        }}
      </van-button>
      <p class="submit-hint">
        选中模型不代表已经接通；只有状态显示“可使用”且确认费用后才会提交任务。
      </p>
    </template>
  </main>

  <van-popup v-model:show="showPaymentSheet" position="bottom" round>
    <section class="payment-sheet" aria-labelledby="payment-sheet-title">
      <span class="step-kicker">付费确认</span>
      <h2 id="payment-sheet-title">{{ selectedProvider?.label }}</h2>
      <p>{{ duration }} 秒 · {{ aspectRatio }} · {{ selectedProvider?.model }}</p>
      <div class="quote-summary">
        <div><span>预估费用</span><strong>{{ quotedAmount || "暂不可估算" }}</strong></div>
        <div><span>结算方式</span><strong>{{ quote?.balance_note || "—" }}</strong></div>
        <div><span>计费说明</span><strong>{{ quote?.billing_note || "—" }}</strong></div>
        <div>
          <span>报价有效期</span>
          <strong>{{ quote ? new Date(quote.expires_at).toLocaleString("zh-CN") : "—" }}</strong>
        </div>
      </div>
      <van-checkbox v-model="paymentAgreed" shape="square">
        我已核对模型、时长和费用，同意提交一次付费生成任务
      </van-checkbox>
      <div class="payment-actions">
        <van-button round plain @click="showPaymentSheet = false">返回修改</van-button>
        <van-button
          round
          type="primary"
          :loading="submitting"
          :disabled="!paymentAgreed || quoteExpired"
          @click="confirmPaidGeneration"
        >
          确认付费并生成
        </van-button>
      </div>
    </section>
  </van-popup>
</template>

<style scoped>
.video-create {
  display: grid;
  gap: 16px;
  max-width: 720px;
  margin: 0 auto;
}

.route-summary,
.model-panel,
.option-panel,
.voice-panel,
.pipeline {
  padding: 16px;
}

.route-summary > span,
.step-kicker {
  color: var(--zy-color-success);
  font-size: 12px;
  font-weight: 650;
}

.route-summary h1 {
  margin: 6px 0 2px;
  color: var(--zy-color-ink);
  font-size: 20px;
}

.route-summary p,
.section-heading p,
.pipeline p,
.submit-hint {
  margin: 0;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.section-heading {
  margin-bottom: 12px;
}

.section-heading h2 {
  margin-top: 3px;
}

.section-heading p {
  margin-top: 4px;
  line-height: 19px;
}

.model-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.model-card {
  min-height: 132px;
  padding: 13px;
  border: 1px solid var(--zy-color-border);
  border-radius: 16px;
  background: #fff;
  color: var(--zy-color-ink);
  text-align: left;
}

.model-card--active {
  border-color: var(--zy-color-brand);
  background: var(--zy-color-brand-soft);
  box-shadow: 0 0 0 1px var(--zy-color-brand);
}

.model-card:disabled {
  cursor: not-allowed;
  opacity: 0.58;
}

.model-empty-hint {
  margin: 12px 2px 0;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.model-card__top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}

.model-card__top strong {
  font-size: 14px;
}

.model-card__model,
.model-card__note {
  display: block;
  margin-top: 7px;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 16px;
  overflow-wrap: anywhere;
}

.model-card__model {
  color: var(--zy-color-ink-soft, #596271);
}

.status-pill {
  flex: 0 0 auto;
  padding: 3px 7px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--zy-color-muted);
  font-size: 10px;
}

.status-pill--ready {
  background: #eaf8ef;
  color: #16884a;
}

.status-pill--preview {
  background: #fff5dd;
  color: #a56600;
}

.option-group {
  display: grid;
  gap: 9px;
  padding: 13px 0;
  border-top: 1px solid var(--zy-color-border);
}

.option-group > span {
  color: var(--zy-color-ink);
  font-size: 13px;
  font-weight: 650;
}

.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.choice-chip {
  min-width: 72px;
  min-height: 44px;
  padding: 0 14px;
  border: 1px solid var(--zy-color-border);
  border-radius: 12px;
  background: #fff;
  color: var(--zy-color-ink);
}

.choice-chip--active {
  border-color: var(--zy-color-brand);
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-weight: 650;
}

.billing-note {
  display: grid;
  gap: 3px;
  margin-top: 4px;
  padding: 12px;
  border-radius: 12px;
  background: #fff8e8;
  color: #76520d;
  font-size: 12px;
  line-height: 18px;
}

.voice-panel {
  padding: 0;
  overflow: hidden;
}

.voice-panel .section-heading {
  padding: 16px 16px 4px;
}

.pipeline ol {
  display: grid;
  gap: 14px;
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

.pipeline li {
  display: grid;
  grid-template-columns: 28px 1fr;
  gap: 10px;
}

.pipeline li > span {
  display: grid;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 12px;
  font-weight: 700;
  place-items: center;
}

.pipeline strong {
  display: block;
  color: var(--zy-color-ink);
  font-size: 14px;
}

.pipeline p {
  margin-top: 2px;
}

.submit-hint {
  margin-top: -8px;
  text-align: center;
}

.payment-sheet {
  display: grid;
  gap: 16px;
  max-height: 88vh;
  padding: 22px 18px calc(22px + env(safe-area-inset-bottom));
  overflow-y: auto;
}

.payment-sheet h2,
.payment-sheet > p {
  margin: 0;
}

.payment-sheet h2 {
  margin-top: -10px;
  color: var(--zy-color-ink);
  font-size: 20px;
}

.payment-sheet > p {
  margin-top: -12px;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.quote-summary {
  display: grid;
  overflow: hidden;
  border: 1px solid var(--zy-color-border);
  border-radius: 14px;
}

.quote-summary > div {
  display: grid;
  grid-template-columns: 82px minmax(0, 1fr);
  gap: 12px;
  padding: 11px 12px;
  border-bottom: 1px solid var(--zy-color-border);
  font-size: 12px;
}

.quote-summary > div:last-child {
  border-bottom: 0;
}

.quote-summary span {
  color: var(--zy-color-muted);
}

.quote-summary strong {
  color: var(--zy-color-ink);
  font-weight: 600;
  line-height: 18px;
}

.payment-actions {
  display: grid;
  grid-template-columns: 1fr 1.4fr;
  gap: 10px;
}

@media (max-width: 389px) {
  .model-list {
    grid-template-columns: 1fr;
  }

  .model-card {
    min-height: 112px;
  }
}
</style>
