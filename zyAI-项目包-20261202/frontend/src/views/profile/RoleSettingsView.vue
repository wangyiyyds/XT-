<script setup lang="ts">
import { areaList } from "@vant/area-data";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import { useAuthStore } from "@/stores/auth";
import type { PersonaDraft, PersonaRecord } from "@/types/api";

type RegionScope = "nationwide" | "regional";
type AreaOption = { text?: string; value?: string };
type AreaConfirmPayload = {
  selectedOptions?: AreaOption[];
  selectedValues?: string[];
};

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const loading = ref(true);
const saving = ref(false);
const personaStatus = ref<PersonaRecord["status"]>("draft");
const identityText = ref("");
const experienceYearsText = ref("");
const regionScope = ref<RegionScope>("nationwide");
const regionText = ref("");
const selectedAreaCode = ref("");
const showAreaPicker = ref(false);

function emptyDraft(): PersonaDraft {
  return {
    name: "我的创作角色",
    onboarding_step: 1,
    positioning: {
      identity_labels: [],
      expertise: "",
      experience_years: null,
      audience: "",
    },
    proof: {
      industry_experience: "",
      service_count: null,
      achievement: "",
      interview_count: null,
      title: "",
      confirmed: false,
    },
    story: { user_story: "", related_difficulty: "", motivation: "", mission: "" },
    voice: {
      catchphrases: [],
      tone: "",
      habits: "",
      forbidden_expressions: [],
      relationship: "",
    },
    local_trust: {
      city: "",
      local_years: null,
      local_cases: "",
      local_topics: "",
      common_questions: "",
    },
    values: {
      principles: "",
      forbidden_claims: [],
      promise_policy: "",
      memorable_sentence: "",
    },
  };
}

const draft = ref<PersonaDraft>(emptyDraft());
const firstSetup = computed(() => !auth.user?.role_ready);
const statusText = computed(() => {
  if (personaStatus.value === "active") return "已启用";
  if (auth.user?.role_ready) return "修改未应用";
  return "待设置";
});

function splitIdentity(value: string): string[] {
  return value
    .split(/[，,、\n]+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 2);
}

function optionalNumber(value: string): number | null {
  if (!value.trim()) return null;
  return Number(value);
}

function payload(): PersonaDraft {
  return {
    ...draft.value,
    name: draft.value.name.trim(),
    onboarding_step: 1,
    positioning: {
      ...draft.value.positioning,
      identity_labels: splitIdentity(identityText.value),
      experience_years: optionalNumber(experienceYearsText.value),
    },
    local_trust: {
      ...draft.value.local_trust,
      city: regionScope.value === "regional" ? regionText.value.trim() : "",
    },
  };
}

function applyRecord(record: PersonaRecord) {
  personaStatus.value = record.status;
  draft.value = {
    name: record.name,
    onboarding_step: record.onboarding_step,
    positioning: record.positioning_json,
    proof: record.proof_json,
    story: record.story_json,
    voice: record.voice_json,
    local_trust: record.local_trust_json,
    values: record.values_json,
  };
  identityText.value = record.positioning_json.identity_labels.join("、");
  experienceYearsText.value = String(record.positioning_json.experience_years ?? "");
  regionText.value = record.local_trust_json.city.trim();
  regionScope.value = regionText.value ? "regional" : "nationwide";
}

function validationErrors(): string[] {
  const current = payload();
  const errors: string[] = [];
  if (current.name.length < 2) errors.push("角色名称");
  if (!current.positioning.identity_labels.length) errors.push("身份");
  if (!current.positioning.expertise.trim()) errors.push("核心专长");
  if (!current.positioning.audience.trim()) errors.push("主要服务对象");
  if (regionScope.value === "regional" && !current.local_trust.city.trim()) errors.push("服务地区");
  return errors;
}

function confirmArea({ selectedOptions = [], selectedValues = [] }: AreaConfirmPayload) {
  const names = selectedOptions
    .map((item) => item.text?.trim() || "")
    .filter((name, index, items) => Boolean(name) && items.indexOf(name) === index);
  regionText.value = names.join(" / ");
  selectedAreaCode.value = selectedValues[selectedValues.length - 1]
    || selectedOptions[selectedOptions.length - 1]?.value
    || "";
  showAreaPicker.value = false;
}

async function load() {
  loading.value = true;
  try {
    const { data } = await api.get<PersonaRecord>("/personas/me");
    applyRecord(data);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "角色信息加载失败") });
  } finally {
    loading.value = false;
  }
}

async function saveAndActivate() {
  const errors = validationErrors();
  if (errors.length) {
    showToast({ type: "fail", message: `请填写：${errors.join("、")}` });
    return;
  }

  saving.value = true;
  try {
    const saved = await api.put<PersonaRecord>("/personas/me/draft", payload());
    applyRecord(saved.data);
    await api.post<PersonaRecord>("/personas/me/activate");
    await auth.refreshUser();
    showToast("创作角色已保存并启用");
    const requested = typeof route.query.redirect === "string" ? route.query.redirect : "";
    const destination = requested.startsWith("/") && !requested.startsWith("/profile/role")
      ? requested
      : "/workspace";
    await router.replace(destination);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "角色保存失败") });
  } finally {
    saving.value = false;
  }
}

async function topAction() {
  if (!firstSetup.value) return;
  await router.replace({ name: "profile" });
}

onMounted(load);
</script>

<template>
  <ZyTopBar
    title="我的创作角色"
    :back="!firstSetup"
    back-fallback="/profile"
    :action-label="firstSetup ? '返回我的' : ''"
    @action="topAction"
  />
  <main class="page page--detail role-page">
    <van-skeleton v-if="loading" :row="7" />
    <form v-else class="role-form surface" @submit.prevent="saveAndActivate">
      <header class="form-heading">
        <div>
          <h1>角色定位</h1>
          <p>设置内容生成时使用的身份和服务地区。</p>
        </div>
        <span>{{ statusText }}</span>
      </header>

      <van-field v-model="draft.name" required label="角色名称" placeholder="例如：老周·AI职业规划师" maxlength="100" />
      <van-field v-model="identityText" required label="身份" placeholder="例如：职业规划师、资深开发者" maxlength="100" />
      <van-field v-model="draft.positioning.expertise" required type="textarea" rows="2" autosize label="核心专长" placeholder="例如：AI应用开发、程序员职业规划" maxlength="200" />
      <van-field v-model="experienceYearsText" type="digit" label="从业年限" placeholder="可不填写" maxlength="2">
        <template #button><span class="field-unit">年</span></template>
      </van-field>
      <van-field v-model="draft.positioning.audience" required type="textarea" rows="2" autosize label="主要服务谁" placeholder="例如：想进入AI行业的大学生、转行者和家长" maxlength="300" />

      <section class="region-section">
        <div class="region-heading">
          <strong>服务范围</strong>
          <small>选择内容主要面向的地区</small>
        </div>
        <van-radio-group v-model="regionScope" direction="horizontal" class="scope-options">
          <van-radio name="nationwide" shape="dot">全国／线上</van-radio>
          <van-radio name="regional" shape="dot">指定地区</van-radio>
        </van-radio-group>
        <van-field
          v-if="regionScope === 'regional'"
          :model-value="regionText"
          required
          readonly
          is-link
          label="服务地区"
          placeholder="请选择省、市、区"
          @click="showAreaPicker = true"
        />
      </section>

      <div class="action-bar">
        <van-button type="primary" native-type="submit" round :loading="saving">保存并启用</van-button>
      </div>
    </form>

    <van-popup v-model:show="showAreaPicker" position="bottom" round safe-area-inset-bottom>
      <van-area
        v-model="selectedAreaCode"
        title="选择服务地区"
        :area-list="areaList"
        @confirm="confirmArea"
        @cancel="showAreaPicker = false"
      />
    </van-popup>
  </main>
</template>

<style scoped>
.role-page { max-width: 720px; margin: 0 auto; padding-bottom: 96px; }
.role-form { overflow: hidden; padding: 18px; }
.form-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
.form-heading h1 { margin: 0; color: var(--zy-color-ink); font-size: 20px; line-height: 28px; }
.form-heading p { margin: 3px 0 0; color: var(--zy-color-muted); font-size: 12px; line-height: 19px; }
.form-heading > span { flex: 0 0 auto; padding: 4px 9px; border-radius: 999px; background: var(--zy-color-brand-soft); color: var(--zy-color-brand); font-size: 11px; font-weight: 700; }
.role-form :deep(.van-cell), .region-section :deep(.van-cell) { padding-right: 0; padding-left: 0; }
.field-unit { color: var(--zy-color-muted); font-size: 13px; }
.region-section { margin-top: 8px; padding-top: 16px; border-top: 1px solid var(--zy-color-line); }
.region-heading { display: grid; gap: 2px; }
.region-heading strong { color: var(--zy-color-ink); font-size: 14px; }
.region-heading small { color: var(--zy-color-muted); font-size: 11px; }
.scope-options { display: flex; gap: 24px; padding: 16px 0 10px; }
.action-bar { position: fixed; z-index: 15; right: 0; bottom: 0; left: 0; display: grid; grid-template-columns: minmax(240px, 420px); justify-content: end; padding: 12px max(var(--zy-space-page), calc((100vw - 720px) / 2)); padding-bottom: calc(12px + env(safe-area-inset-bottom)); border-top: 1px solid var(--zy-color-line); background: color-mix(in srgb, var(--zy-color-bg) 96%, transparent); backdrop-filter: blur(12px); }
@media (max-width: 480px) {
  .role-form { padding: 16px; }
  .action-bar { grid-template-columns: 1fr; }
}
</style>
