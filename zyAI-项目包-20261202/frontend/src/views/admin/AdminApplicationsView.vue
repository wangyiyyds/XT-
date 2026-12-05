<script setup lang="ts">
import { onMounted, ref } from "vue";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { RegistrationApplication } from "@/types/api";

type AccountSection = "pending" | "running" | "disabled";

const activeSection = ref<AccountSection>("pending");
const applications = ref<RegistrationApplication[]>([]);
const total = ref(0);
const loading = ref(true);
const operatingId = ref<number | null>(null);

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}

async function load() {
  loading.value = true;
  try {
    const params: Record<string, string | number | boolean> = {
      status: activeSection.value === "pending" ? "pending" : "active",
      page: 1,
      page_size: 100,
    };
    if (activeSection.value !== "pending") {
      params.runtime_enabled = activeSection.value === "running";
    }
    const { data } = await api.get<{
      items: RegistrationApplication[];
      total: number;
      page: number;
      page_size: number;
    }>("/admin/applications", { params });
    applications.value = data.items;
    total.value = data.total;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "注册申请加载失败") });
  } finally {
    loading.value = false;
  }
}

async function approve(application: RegistrationApplication) {
  try {
    await showConfirmDialog({
      title: "通过注册申请",
      message: `确认允许“${application.nickname}”登录并使用系统吗？`,
      confirmButtonText: "审核通过",
    });
  } catch {
    return;
  }

  operatingId.value = application.id;
  try {
    await api.patch(`/admin/applications/${application.id}/approve`);
    showToast("申请已通过，用户现在可以登录");
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "审核操作失败") });
  } finally {
    operatingId.value = null;
  }
}

async function updateRuntime(application: RegistrationApplication, enabled: boolean) {
  try {
    await showConfirmDialog({
      title: enabled ? "恢复账号运行" : "禁用账号运行",
      message: enabled
        ? `确认恢复“${application.nickname}”的账号运行吗？恢复后用户需要重新登录。`
        : `确认禁用“${application.nickname}”吗？当前登录会话将立即失效，历史数据不会删除。`,
      confirmButtonText: enabled ? "恢复运行" : "确认禁用",
      confirmButtonColor: enabled ? undefined : "var(--zy-color-danger)",
    });
  } catch {
    return;
  }

  operatingId.value = application.id;
  try {
    await api.patch(`/admin/applications/${application.id}/runtime-status`, { enabled });
    showToast(enabled ? "账号已恢复运行，用户可以重新登录" : "账号已禁用，现有会话已失效");
    await load();
  } catch (error) {
    showToast({
      type: "fail",
      message: errorMessage(error, enabled ? "恢复运行失败" : "禁用账号失败"),
    });
  } finally {
    operatingId.value = null;
  }
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="注册账号管理" />
  <main class="page page--detail applications-page">
    <header>
      <span>超级管理员</span>
      <h1>注册账号管理</h1>
      <p>审核通过不可撤销；已通过账号可以随时禁用或恢复运行。</p>
    </header>

    <van-tabs v-model:active="activeSection" shrink @change="load">
      <van-tab title="待审核" name="pending" />
      <van-tab title="运行中" name="running" />
      <van-tab title="已禁用" name="disabled" />
    </van-tabs>

    <van-skeleton v-if="loading" :row="6" />
    <ZyEmptyState
      v-else-if="applications.length === 0"
      icon="friends-o"
      :title="
        activeSection === 'pending'
          ? '暂无待审核申请'
          : activeSection === 'running'
            ? '暂无运行中账号'
            : '暂无已禁用账号'
      "
      :description="activeSection === 'pending' ? '新的注册申请会显示在这里。' : '账号运行状态变更后会显示在对应列表。'"
    />
    <section v-else class="application-list" :aria-label="`共 ${total} 条注册申请`">
      <article v-for="application in applications" :key="application.id" class="application-card surface">
        <div class="application-card__main">
          <div>
            <strong>{{ application.nickname }}</strong>
            <van-tag :type="application.status === 'pending' ? 'warning' : 'success'" plain>{{ application.status === "pending" ? "待审核" : "已通过" }}</van-tag>
            <van-tag v-if="application.status === 'active'" :type="application.runtime_enabled ? 'primary' : 'danger'" plain>{{ application.runtime_enabled ? "运行中" : "已禁用" }}</van-tag>
          </div>
          <p>{{ application.phone }}</p>
          <small>提交时间：{{ formatTime(application.created_at) }}</small>
          <small v-if="application.runtime_status_changed_at">
            状态变更：{{ formatTime(application.runtime_status_changed_at) }}
          </small>
        </div>
        <van-button
          v-if="application.status === 'pending'"
          type="primary"
          size="small"
          round
          :loading="operatingId === application.id"
          :disabled="operatingId !== null"
          @click="approve(application)"
        >
          审核通过
        </van-button>
        <van-button
          v-else-if="application.runtime_enabled"
          type="danger"
          plain
          size="small"
          round
          :loading="operatingId === application.id"
          :disabled="operatingId !== null"
          @click="updateRuntime(application, false)"
        >
          禁用
        </van-button>
        <van-button
          v-else
          type="primary"
          size="small"
          round
          :loading="operatingId === application.id"
          :disabled="operatingId !== null"
          @click="updateRuntime(application, true)"
        >
          恢复运行
        </van-button>
      </article>
    </section>
  </main>
</template>

<style scoped>
.applications-page {
  display: grid;
  gap: 16px;
  align-content: start;
  max-width: 760px;
  margin: 0 auto;
}

.applications-page header > span {
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 700;
}

.applications-page h1 {
  margin: 4px 0;
  font-size: 22px;
}

.applications-page header p {
  margin: 4px 0;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 19px;
}

.application-list {
  display: grid;
  gap: 10px;
}

.application-card {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  padding: 16px;
}

.application-card__main {
  flex: 1;
  min-width: 0;
}

.application-card__main > div {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.application-card p {
  margin: 7px 0 4px;
  color: var(--zy-color-ink);
  font-size: 13px;
}

.application-card small {
  display: block;
  color: var(--zy-color-muted);
  font-size: 11px;
}

.application-card small + small {
  margin-top: 3px;
}

.application-card > .van-button {
  flex: none;
  min-width: 80px;
  padding-inline: 16px;
}
</style>
