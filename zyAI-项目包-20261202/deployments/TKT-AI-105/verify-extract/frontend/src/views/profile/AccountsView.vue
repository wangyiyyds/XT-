<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { Capabilities, SocialAccount } from "@/types/api";

const route = useRoute();
const accounts = ref<SocialAccount[]>([]);
const capabilities = ref<Capabilities | null>(null);
const loading = ref(true);
const binding = ref("");
const showManual = ref(false);
const manualUid = ref("");
const manualNickname = ref("");

const configuredCount = computed(
  () => Object.values(capabilities.value?.platforms || {}).filter((item) => item.configured).length,
);

function platformLabel(platform: string) {
  return { douyin: "抖音", kuaishou: "快手", wechat: "视频号" }[platform] || platform;
}

async function load() {
  loading.value = true;
  try {
    const [accountResponse, capabilityResponse] = await Promise.all([
      api.get<{ items: SocialAccount[] }>("/social-accounts"),
      api.get<Capabilities>("/system/capabilities"),
    ]);
    accounts.value = accountResponse.data.items;
    capabilities.value = capabilityResponse.data;
    if (route.query.bind === "failed") showToast({ type: "fail", message: "账号授权失败，请重试" });
    if (typeof route.query.bind === "string" && route.query.bind !== "failed") {
      showToast(`${platformLabel(route.query.bind)}账号已绑定`);
    }
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "账号状态加载失败") });
  } finally {
    loading.value = false;
  }
}

async function bind(platform: string) {
  if (platform === "wechat" && capabilities.value?.platforms.wechat?.mode === "manual") {
    showManual.value = true;
    return;
  }
  binding.value = platform;
  try {
    const response = await api.post<{
      mode: "oauth" | "manual";
      authorization_url?: string;
    }>("/social-accounts/bind", { platform });
    if (response.data.authorization_url) window.location.assign(response.data.authorization_url);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "账号绑定入口创建失败") });
  } finally {
    binding.value = "";
  }
}

async function saveManual() {
  if (!manualUid.value.trim() || !manualNickname.value.trim()) {
    showToast("请填写账号标识和名称");
    return;
  }
  try {
    await api.post("/social-accounts/manual", {
      platform: "wechat",
      platform_uid: manualUid.value.trim(),
      platform_nickname: manualNickname.value.trim(),
    });
    showManual.value = false;
    manualUid.value = "";
    manualNickname.value = "";
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "视频号账号保存失败") });
  }
}

async function remove(account: SocialAccount) {
  try {
    await showConfirmDialog({
      title: `解绑${platformLabel(account.platform)}账号？`,
      message: "解绑后将无法继续发布或同步互动，历史记录仍会保留。",
      confirmButtonText: "确认解绑",
      confirmButtonColor: "var(--zy-color-danger)",
    });
  } catch {
    return;
  }
  try {
    await api.delete(`/social-accounts/${account.id}`);
    accounts.value = accounts.value.filter((item) => item.id !== account.id);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "账号解绑失败") });
  }
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="平台账号" />
  <main class="page page--detail accounts-page">
    <van-skeleton v-if="loading" :row="8" />
    <template v-else>
      <section class="account-summary surface">
        <div>
          <span>接入状态</span>
          <strong>{{ accounts.filter((item) => item.status === "active").length }} 个账号已连接</strong>
        </div>
        <span>{{ configuredCount }} / 3 平台可用</span>
      </section>

      <section v-if="accounts.length" class="account-list surface">
        <article v-for="account in accounts" :key="account.id">
          <div class="account-avatar">
            <img v-if="account.platform_avatar" :src="account.platform_avatar" alt="" />
            <span v-else>{{ platformLabel(account.platform).slice(0, 1) }}</span>
          </div>
          <div>
            <strong>{{ account.platform_nickname }}</strong>
            <p>{{ platformLabel(account.platform) }} · {{ account.status === "active" ? "授权有效" : "需要重新授权" }}</p>
            <small>{{ account.scope || "未返回权限范围" }}</small>
          </div>
          <button type="button" :aria-label="`解绑${account.platform_nickname}`" @click="remove(account)">
            <van-icon name="delete-o" />
          </button>
        </article>
      </section>

      <section class="integration-section">
        <div class="integration-heading">
          <span>视频生成模型</span>
          <small>仅展示服务端真实配置状态</small>
        </div>
        <div class="provider-list">
          <article
            v-for="provider in capabilities?.video.providers"
            :key="provider.id"
            class="provider-card surface"
          >
            <div class="provider-title">
              <span>{{ provider.label.slice(0, 1) }}</span>
              <div>
                <h2>{{ provider.label }}</h2>
                <p>{{ provider.model }}</p>
              </div>
              <i :class="{ ready: provider.configured }">
                {{ provider.configured ? "配置就绪" : "待填密钥" }}
              </i>
            </div>
            <p class="provider-note">{{ provider.note }}</p>
            <p v-if="provider.missing.length" class="missing">
              缺少：{{ provider.missing.join("、") }}
            </p>
          </article>
        </div>
      </section>

      <div class="integration-heading">
        <span>内容发布平台</span>
        <small>授权能力以平台实际审批为准</small>
      </div>
      <section class="provider-list">
        <article v-for="platform in ['douyin', 'kuaishou', 'wechat']" :key="platform" class="provider-card surface">
          <div class="provider-title">
            <span>{{ platformLabel(platform).slice(0, 1) }}</span>
            <div>
              <h2>{{ platformLabel(platform) }}</h2>
              <p>
                {{
                  capabilities?.platforms[platform]?.mode === "manual"
                    ? "手动发布交接"
                    : "官方 OAuth 授权"
                }}
              </p>
            </div>
            <i :class="{ ready: capabilities?.platforms[platform]?.configured }">
              {{ capabilities?.platforms[platform]?.configured ? "配置就绪" : "待填密钥" }}
            </i>
          </div>
          <p v-if="capabilities?.platforms[platform]?.missing?.length" class="missing">
            缺少：{{ capabilities.platforms[platform].missing?.join("、") }}
          </p>
          <div class="ability-row">
            <span :class="{ on: capabilities?.platforms[platform]?.auto_publish }">自动发布</span>
            <span :class="{ on: capabilities?.platforms[platform]?.comments }">评论</span>
            <span :class="{ on: capabilities?.platforms[platform]?.messages }">私信</span>
          </div>
          <van-button
            block
            round
            plain
            :loading="binding === platform"
            :disabled="
              platform !== 'wechat' &&
              !capabilities?.platforms[platform]?.configured
            "
            @click="bind(platform)"
          >
            {{
              accounts.some((item) => item.platform === platform && item.status === "active")
                ? "绑定另一个账号"
                : platform === "wechat" && capabilities?.platforms.wechat?.mode === "manual"
                  ? "登记发布账号"
                  : "前往官方授权"
            }}
          </van-button>
        </article>
      </section>

      <CapabilityNotice
        title="密钥只保存在服务端"
        description="浏览器不会接触平台 Secret 或访问令牌；OAuth Token 会加密后写入数据库。平台未授予的特殊能力会保持关闭。"
      />
    </template>
  </main>

  <van-popup v-model:show="showManual" position="bottom" round>
    <section class="manual-sheet">
      <h2>登记视频号发布目标</h2>
      <p>这里只记录账号名称，发布仍由你在视频号助手中完成。</p>
      <van-field v-model="manualUid" label="账号标识" placeholder="例如 wx-channel-main" />
      <van-field v-model="manualNickname" label="显示名称" placeholder="例如 品牌主账号" />
      <div class="button-row">
        <van-button round plain @click="showManual = false">取消</van-button>
        <van-button round type="primary" @click="saveManual">保存账号</van-button>
      </div>
    </section>
  </van-popup>
</template>

<style scoped>
.accounts-page {
  display: grid;
  gap: 16px;
  max-width: 720px;
  margin: 0 auto;
}

.account-summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
}

.account-summary span,
.account-summary p {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.account-summary strong {
  display: block;
  margin-top: 3px;
  color: var(--zy-color-ink);
  font-size: 18px;
}

.account-list {
  overflow: hidden;
}

.account-list article {
  display: grid;
  grid-template-columns: 44px 1fr 44px;
  gap: 12px;
  align-items: center;
  min-height: 82px;
  padding: 12px 8px 12px 14px;
  border-bottom: 1px solid var(--zy-color-line);
}

.account-list article:last-child {
  border-bottom: 0;
}

.account-avatar,
.provider-title > span {
  display: grid;
  overflow: hidden;
  border-radius: 12px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-weight: 700;
  place-items: center;
}

.account-avatar {
  width: 44px;
  height: 44px;
}

.account-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.account-list strong,
.account-list p,
.account-list small {
  display: block;
}

.account-list strong {
  color: var(--zy-color-ink);
}

.account-list p,
.account-list small {
  margin: 1px 0 0;
  overflow: hidden;
  color: var(--zy-color-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-list button {
  width: 44px;
  height: 44px;
  border: 0;
  background: transparent;
  color: var(--zy-color-danger);
  font-size: 19px;
}

.provider-list {
  display: grid;
  gap: 12px;
}

.integration-section {
  display: grid;
  gap: 10px;
}

.integration-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px;
  color: var(--zy-color-ink);
  font-size: 14px;
  font-weight: 650;
}

.integration-heading small {
  color: var(--zy-color-muted);
  font-size: 10px;
  font-weight: 400;
}

.provider-card {
  padding: 16px;
}

.provider-title {
  display: grid;
  grid-template-columns: 44px 1fr auto;
  gap: 12px;
  align-items: center;
}

.provider-title > span {
  width: 44px;
  height: 44px;
}

.provider-title h2,
.provider-title p {
  margin: 0;
}

.provider-title h2 {
  color: var(--zy-color-ink);
  font-size: 16px;
}

.provider-title p {
  color: var(--zy-color-muted);
  font-size: 11px;
}

.provider-title i {
  padding: 3px 7px;
  border-radius: 999px;
  background: var(--zy-color-warning-soft);
  color: var(--zy-color-warning);
  font-size: 10px;
  font-style: normal;
}

.provider-title i.ready {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.missing {
  margin: 12px 0 0;
  color: var(--zy-color-warning);
  font-size: 11px;
  word-break: break-word;
}

.provider-note {
  margin: 12px 0 0;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.ability-row {
  display: flex;
  gap: 8px;
  margin: 12px 0;
}

.ability-row span {
  padding: 3px 7px;
  border-radius: 999px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 10px;
}

.ability-row span.on {
  background: var(--zy-color-success-soft);
  color: var(--zy-color-success);
}

.manual-sheet {
  padding: 22px 16px calc(20px + env(safe-area-inset-bottom));
}

.manual-sheet h2 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 19px;
}

.manual-sheet > p {
  margin: 4px 0 12px;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.manual-sheet .button-row {
  margin-top: 18px;
}
</style>
