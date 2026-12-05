<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import SensitiveConfigConfirmDialog from "@/components/SensitiveConfigConfirmDialog.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { PerformanceFormula } from "@/types/api";

interface SystemParameter {
  key: string;
  value: string;
  description: string;
  updated_at: string | null;
}

const loading = ref(true);
const promptSaving = ref(false);
const formulaSaving = ref(false);
const prompt = ref("");
const description = ref("");
const performanceFormula = ref<PerformanceFormula | null>(null);
const confirmVisible = ref(false);
const configPassword = ref("");
const pendingSave = ref<"prompt" | "formula">("prompt");

const formulaValid = computed(() => Boolean(
  performanceFormula.value
  && Object.values(performanceFormula.value.weights).every(
    (value) => Number.isInteger(value) && value >= 0 && value <= 1_000,
  )
  && Object.values(performanceFormula.value.thresholds).every(
    (value) => Number.isInteger(value) && value >= 0 && value <= 10_000_000_000,
  )
  && Number.isInteger(performanceFormula.value.total_score_threshold)
  && performanceFormula.value.total_score_threshold >= 0
  && performanceFormula.value.total_score_threshold <= 10_000_000_000,
));
const saving = computed(() => promptSaving.value || formulaSaving.value);
const confirmSummary = computed(() => pendingSave.value === "prompt"
  ? `将更新全局系统提示词 sys_prompt，共 ${prompt.value.trim().length} 个字符。`
  : "将更新五项指标、加权总分最低值和自动入库规则。");

async function load() {
  loading.value = true;
  try {
    const [parameterResponse, formulaResponse] = await Promise.all([
      api.get<{ items: SystemParameter[]; total: number }>("/system/parameters"),
      api.get<PerformanceFormula>("/system/performance-formula"),
    ]);
    const parameter = parameterResponse.data.items.find((item) => item.key === "sys_prompt");
    prompt.value = parameter?.value || "";
    description.value = parameter?.description || "";
    performanceFormula.value = formulaResponse.data;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "系统参数加载失败") });
  } finally {
    loading.value = false;
  }
}

function requestPromptSave() {
  if (!prompt.value.trim() || saving.value) return;
  pendingSave.value = "prompt";
  configPassword.value = "";
  confirmVisible.value = true;
}

function requestFormulaSave() {
  if (!formulaValid.value || saving.value) return;
  pendingSave.value = "formula";
  configPassword.value = "";
  confirmVisible.value = true;
}

async function savePrompt() {
  if (!configPassword.value) return;
  if (!prompt.value.trim() || saving.value) return;
  promptSaving.value = true;
  try {
    const { data } = await api.put<SystemParameter>("/system/parameters/sys_prompt", {
      value: prompt.value.trim(),
      config_password: configPassword.value,
    });
    prompt.value = data.value;
    configPassword.value = "";
    confirmVisible.value = false;
    showToast("系统提示词已保存并全局生效");
  } catch (error) {
    configPassword.value = "";
    showToast({ type: "fail", message: errorMessage(error, "系统提示词保存失败") });
  } finally {
    promptSaving.value = false;
  }
}

async function saveFormula() {
  if (!configPassword.value || !performanceFormula.value || !formulaValid.value || saving.value) return;
  formulaSaving.value = true;
  try {
    const { data } = await api.put<PerformanceFormula>("/system/performance-formula", {
      weights: performanceFormula.value.weights,
      thresholds: performanceFormula.value.thresholds,
      total_score_threshold: performanceFormula.value.total_score_threshold,
      auto_import_enabled: performanceFormula.value.auto_import_enabled,
      config_password: configPassword.value,
    });
    performanceFormula.value = data;
    configPassword.value = "";
    confirmVisible.value = false;
    showToast("内容表现评分配置已保存");
  } catch (error) {
    configPassword.value = "";
    showToast({ type: "fail", message: errorMessage(error, "评分配置保存失败") });
  } finally {
    formulaSaving.value = false;
  }
}

function save() {
  if (pendingSave.value === "formula") {
    return saveFormula();
  }
  return savePrompt();
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="系统参数配置" />
  <main class="page page--detail parameter-page">
    <header>
      <span>超级管理员</span>
      <h1>系统参数配置</h1>
      <p>集中管理全局提示词和内容表现评分规则，修改后作用于后续操作。</p>
    </header>
    <van-skeleton v-if="loading" :row="8" />
    <template v-else>
      <form class="surface panel" @submit.prevent="requestPromptSave">
        <div class="key-row"><strong>sys_prompt</strong><small>全局提示词</small></div>
        <p>{{ description }}</p>
        <label>
          <span>提示词内容</span>
          <textarea v-model="prompt" rows="12" maxlength="20000" spellcheck="false" />
          <small>{{ prompt.length }} / 20000 字</small>
        </label>
        <aside><van-icon name="info-o" />修改后立即作用于后续生成，已生成的文案不会自动改写。</aside>
        <van-button block round type="primary" native-type="submit" :loading="promptSaving" :disabled="!prompt.trim()">保存系统提示词</van-button>
      </form>

      <form v-if="performanceFormula" class="surface panel score-panel" @submit.prevent="requestFormulaSave">
        <div class="key-row"><strong>内容表现评分</strong><small>全局规则</small></div>
        <p>每项权重独立计算；五项全部达到最低值，或加权总分达到最低值，满足任一条件即达标。</p>
        <div class="score-table score-table--header"><span>指标</span><span>权重（%）</span><span>达标值</span></div>
        <label class="score-table"><span>播放量</span><input v-model.number="performanceFormula.weights.view" type="number" min="0" max="1000"><input v-model.number="performanceFormula.thresholds.view" type="number" min="0"></label>
        <label class="score-table"><span>转发量</span><input v-model.number="performanceFormula.weights.share" type="number" min="0" max="1000"><input v-model.number="performanceFormula.thresholds.share" type="number" min="0"></label>
        <label class="score-table"><span>点赞量</span><input v-model.number="performanceFormula.weights.like" type="number" min="0" max="1000"><input v-model.number="performanceFormula.thresholds.like" type="number" min="0"></label>
        <label class="score-table"><span>评论量</span><input v-model.number="performanceFormula.weights.comment" type="number" min="0" max="1000"><input v-model.number="performanceFormula.thresholds.comment" type="number" min="0"></label>
        <label class="score-table"><span>私信量</span><input v-model.number="performanceFormula.weights.private_message" type="number" min="0" max="1000"><input v-model.number="performanceFormula.thresholds.private_message" type="number" min="0"></label>
        <label class="total-threshold-row"><span>加权总分最低值</span><input v-model.number="performanceFormula.total_score_threshold" type="number" min="0" max="10000000000"></label>
        <label class="switch-row"><span>达标后自动加入高频文案知识库</span><van-switch v-model="performanceFormula.auto_import_enabled" size="22" /></label>
        <aside><van-icon name="info-o" />新配置作用于之后保存的数据；历史记录下次更新时按新规则重新计算。</aside>
        <van-button block round type="primary" native-type="submit" :loading="formulaSaving" :disabled="!formulaValid">保存评分配置</van-button>
      </form>
    </template>
    <SensitiveConfigConfirmDialog
      v-model:show="confirmVisible"
      v-model:password="configPassword"
      :summary="confirmSummary"
      :loading="saving"
      @confirm="save"
    />
  </main>
</template>

<style scoped>
.parameter-page{display:grid;gap:16px;max-width:760px;margin:0 auto}.parameter-page header span{color:var(--zy-color-brand);font-size:11px;font-weight:700}.parameter-page h1{margin:4px 0;font-size:22px}.parameter-page p{margin:4px 0;color:var(--zy-color-muted);font-size:12px;line-height:19px}.panel{display:grid;gap:13px;padding:18px}.key-row{display:flex;justify-content:space-between;align-items:center}.key-row strong{font-family:monospace;font-size:15px}.key-row small{padding:4px 8px;border-radius:999px;background:var(--zy-color-brand-soft);color:var(--zy-color-brand)}.panel label{display:grid;gap:7px;font-size:12px;font-weight:600}.panel textarea,.score-table input,.total-threshold-row input{box-sizing:border-box;width:100%;padding:10px 12px;border:1px solid var(--zy-color-line);border-radius:8px;background:#fff;font:inherit}.panel textarea{resize:vertical;line-height:20px}.panel label small{text-align:right;color:var(--zy-color-muted);font-weight:400}.panel aside{display:flex;gap:7px;padding:11px;border-radius:8px;background:var(--zy-color-brand-soft);color:var(--zy-color-brand);font-size:11px;line-height:18px}.score-panel{margin-top:16px}.score-table{display:grid!important;grid-template-columns:minmax(72px,1fr) minmax(90px,120px) minmax(110px,160px);gap:10px;align-items:center}.score-table--header{color:var(--zy-color-muted);font-size:11px;font-weight:700}.total-threshold-row{grid-template-columns:minmax(120px,1fr) minmax(110px,160px);align-items:center}.switch-row{display:flex!important;align-items:center;justify-content:space-between}.switch-row span{font-size:13px}@media(max-width:480px){.score-table{grid-template-columns:70px 1fr 1.2fr;gap:7px}.score-table input{padding:9px 7px}}
</style>
