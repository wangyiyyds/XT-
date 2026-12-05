<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { showConfirmDialog } from "vant";

import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const router = useRouter();
const maskedPhone = computed(() =>
  auth.user?.phone.replace(/^(\d{3})\d{4}(\d{4})$/, "$1****$2"),
);

async function logout() {
  try {
    await showConfirmDialog({
      title: "退出登录",
      message: "退出后需要重新验证账号，未保存的编辑内容可能丢失。",
      confirmButtonText: "退出登录",
    });
  } catch {
    return;
  }
  await auth.logout();
  await router.replace({ name: "login" });
}
</script>

<template>
  <main class="page profile-page">
    <section class="profile-card">
      <div class="profile-avatar" aria-hidden="true">
        {{ auth.user?.nickname?.slice(0, 1) || "智" }}
      </div>
      <div>
        <h1>{{ auth.user?.nickname || "代理账号" }}</h1>
        <p>{{ maskedPhone }}</p>
      </div>
      <span>{{ auth.user?.plan_type === "free" ? "免费版" : auth.user?.plan_type }}</span>
    </section>

    <section class="usage-card surface">
      <div>
        <span>本月生成用量</span>
        <strong>{{ auth.user?.used_quota ?? "—" }} / {{ auth.user?.monthly_quota ?? "—" }}</strong>
      </div>
      <van-progress
        :percentage="
          auth.user?.monthly_quota
            ? Math.min(100, (auth.user.used_quota / auth.user.monthly_quota) * 100)
            : 0
        "
        :show-pivot="false"
        color="var(--zy-color-brand)"
        track-color="var(--zy-color-surface-2)"
      />
      <p>套餐价格与升级能力尚未配置，当前仅显示真实用量。</p>
    </section>

    <van-cell-group inset class="profile-group">
      <van-cell title="数据看板" label="查看真实运营数据与空状态" is-link to="/profile/dashboard">
        <template #icon><van-icon name="chart-trending-o" class="cell-icon" /></template>
      </van-cell>
      <van-cell title="平台账号" label="授权状态与能力范围" is-link to="/profile/accounts">
        <template #icon><van-icon name="link-o" class="cell-icon" /></template>
      </van-cell>
      <van-cell
        title="我的知识库"
        label="喂入资料，选题和文案按需检索"
        is-link
        to="/profile/knowledge-bases"
      >
        <template #icon><van-icon name="records-o" class="cell-icon" /></template>
      </van-cell>
      <van-cell title="生成偏好" label="默认平台、时长与音色" is-link>
        <template #icon><van-icon name="setting-o" class="cell-icon" /></template>
      </van-cell>
    </van-cell-group>

    <van-cell-group inset class="profile-group">
      <van-cell title="登录与安全" is-link>
        <template #icon><van-icon name="shield-o" class="cell-icon" /></template>
      </van-cell>
      <van-cell title="协议与隐私" is-link to="/legal/privacy">
        <template #icon><van-icon name="description-o" class="cell-icon" /></template>
      </van-cell>
      <van-cell title="关于智营AI" value="开发版 0.1.0" is-link>
        <template #icon><van-icon name="info-o" class="cell-icon" /></template>
      </van-cell>
    </van-cell-group>

    <van-button block plain round class="logout-button" @click="logout">退出登录</van-button>
  </main>
</template>

<style scoped>
.profile-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.profile-card {
  display: grid;
  grid-template-columns: 52px 1fr auto;
  gap: 12px;
  align-items: center;
  padding-top: calc(8px + env(safe-area-inset-top));
}

.profile-avatar {
  display: grid;
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: var(--zy-color-brand);
  color: #fff;
  font-size: 21px;
  font-weight: 700;
  place-items: center;
}

.profile-card h1 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 20px;
  line-height: 28px;
}

.profile-card p {
  margin: 2px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
}

.profile-card > span {
  padding: 4px 9px;
  border-radius: 999px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 11px;
}

.usage-card {
  padding: 16px;
}

.usage-card > div {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 12px;
}

.usage-card span {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.usage-card strong {
  color: var(--zy-color-ink);
  font-size: 17px;
}

.usage-card p {
  margin: 10px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 18px;
}

.profile-group {
  margin: 0;
}

.cell-icon {
  margin-right: 10px;
  color: var(--zy-color-brand);
  font-size: 20px;
}

.unbound {
  color: var(--zy-color-warning);
}

.logout-button {
  margin-top: 4px;
}
</style>
