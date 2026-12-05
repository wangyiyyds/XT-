<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { showToast } from "vant";
import { api, errorMessage } from "@/api/client";
import SensitiveConfigConfirmDialog from "@/components/SensitiveConfigConfirmDialog.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";

type Provider = "qwen" | "deepseek";
interface ModelSetting {
  provider: Provider;
  model: string;
  model_catalog: Record<Provider, string[]>;
  api_key_configured: boolean;
  missing_key_name?: string | null;
}

const loading = ref(true);
const saving = ref(false);
const setting = ref<ModelSetting | null>(null);
const provider = ref<Provider>("qwen");
const selectedModel = ref("");
const customModel = ref("");
const apiKey = ref("");
const showApiKey = ref(false);
const confirmVisible = ref(false);
const configPassword = ref("");
const pendingAction = ref<"save" | "clear">("save");
const models = computed(() => setting.value?.model_catalog[provider.value] || []);
const effectiveModel = computed(() => selectedModel.value === "custom" ? customModel.value.trim() : selectedModel.value);
const pendingSummary = computed(() => {
  const providerLabel = provider.value === "deepseek" ? "DeepSeek" : "通义千问";
  if (pendingAction.value === "clear") {
    return `将清除 ${providerLabel} 的调用凭证，模型保持为 ${effectiveModel.value}。`;
  }
  const keyChange = apiKey.value.trim() ? "，并设置或替换调用凭证" : "，调用凭证保持不变";
  return `将全局生成模型修改为 ${providerLabel} / ${effectiveModel.value}${keyChange}。`;
});

function selectStoredModel(model: string) {
  if (models.value.includes(model)) selectedModel.value = model;
  else { selectedModel.value = "custom"; customModel.value = model; }
}

watch(provider, (nextProvider) => {
  if (setting.value?.provider === nextProvider) {
    selectStoredModel(setting.value.model);
    return;
  }
  const first = models.value[0];
  selectedModel.value = first || "custom";
  customModel.value = "";
});

async function load() {
  loading.value = true;
  try {
    setting.value = (await api.get<ModelSetting>("/system/generation-model")).data;
    provider.value = setting.value.provider;
    selectStoredModel(setting.value.model);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "模型配置加载失败") });
  } finally { loading.value = false; }
}

function requestChange(action: "save" | "clear") {
  if (!effectiveModel.value || saving.value) return;
  pendingAction.value = action;
  configPassword.value = "";
  confirmVisible.value = true;
}

async function applyChange() {
  if (!effectiveModel.value || !configPassword.value || saving.value) return;
  const action = pendingAction.value;
  saving.value = true;
  try {
    setting.value = (await api.put<ModelSetting>("/system/generation-model", {
      provider: provider.value,
      model: effectiveModel.value,
      api_key: action === "save" ? apiKey.value.trim() || undefined : undefined,
      clear_api_key: action === "clear",
      config_password: configPassword.value,
    })).data;
    apiKey.value = "";
    configPassword.value = "";
    confirmVisible.value = false;
    showToast(action === "clear" ? "该供应商调用凭证已清除" : "全局生成模型已更新");
  } catch (error) {
    configPassword.value = "";
    showToast({
      type: "fail",
      message: errorMessage(error, action === "clear" ? "凭证清除失败" : "模型配置保存失败"),
    });
  } finally { saving.value = false; }
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="模型管理" />
  <main class="page page--detail model-admin">
    <header><span>超级管理员</span><h1>方案生成模型</h1><p>该配置对所有代理生效，用于选题、对话文案和结构化方案。</p></header>
    <van-skeleton v-if="loading" :row="6" />
    <section v-else class="surface panel">
      <label><span>模型供应商</span><select v-model="provider"><option value="qwen">通义千问</option><option value="deepseek">DeepSeek</option></select></label>
      <label><span>模型</span><select v-model="selectedModel"><option v-for="model in models" :key="model" :value="model">{{ model }}</option><option value="custom">自定义兼容模型</option></select></label>
      <label v-if="selectedModel === 'custom'"><span>模型名称</span><input v-model="customModel" maxlength="100" placeholder="输入 API 支持的模型 ID" /></label>
      <label>
        <span>API Key（留空表示不修改）</span>
        <div class="secret-input">
          <input v-model="apiKey" :type="showApiKey ? 'text' : 'password'" maxlength="500" autocomplete="new-password" placeholder="输入后将加密保存，不会再次显示" />
          <button type="button" @click="showApiKey = !showApiKey">{{ showApiKey ? "隐藏" : "显示" }}</button>
        </div>
      </label>
      <div class="status" :class="setting?.api_key_configured && setting.provider === provider ? 'ready' : 'warning'">
        <strong>{{ setting?.api_key_configured && setting.provider === provider ? "调用凭证已配置" : "调用凭证待配置" }}</strong>
        <p v-if="!(setting?.api_key_configured && setting.provider === provider)">请在本地环境文件中填写 {{ provider === "deepseek" ? "DEEPSEEK_API_KEY" : "LLM_API_KEY" }}，后台不会保存或展示密钥。</p>
      </div>
      <van-button type="primary" round block :disabled="!effectiveModel" @click="requestChange('save')">保存并全局生效</van-button>
      <van-button v-if="setting?.api_key_configured && setting.provider === provider" plain round block @click="requestChange('clear')">清除当前供应商凭证</van-button>
    </section>
    <SensitiveConfigConfirmDialog
      v-model:show="confirmVisible"
      v-model:password="configPassword"
      :summary="pendingSummary"
      :loading="saving"
      @confirm="applyChange"
    />
  </main>
</template>

<style scoped>
.model-admin{display:grid;gap:16px;max-width:680px;margin:0 auto}.model-admin header span{color:var(--zy-color-brand);font-size:11px;font-weight:700}.model-admin h1{margin:4px 0;font-size:22px}.model-admin p{margin:4px 0;color:var(--zy-color-muted);font-size:12px;line-height:19px}.panel{display:grid;gap:14px;padding:18px}.panel label{display:grid;gap:7px;font-size:12px;font-weight:600}.panel input,.panel select{width:100%;padding:12px;border:1px solid var(--zy-color-line);border-radius:8px;background:#fff;font:inherit}.secret-input{display:grid;grid-template-columns:1fr auto}.secret-input input{border-radius:8px 0 0 8px}.secret-input button{padding:0 14px;border:1px solid var(--zy-color-line);border-left:0;border-radius:0 8px 8px 0;background:#fff;color:var(--zy-color-brand)}.status{padding:12px;border-radius:8px}.status.ready{background:var(--zy-color-success-soft);color:var(--zy-color-success)}.status.warning{background:var(--zy-color-warning-soft);color:var(--zy-color-warning)}.status p{color:inherit}
</style>
