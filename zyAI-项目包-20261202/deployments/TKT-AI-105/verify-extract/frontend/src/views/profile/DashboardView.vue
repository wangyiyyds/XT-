<script setup lang="ts">
import { BarChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { init, use, type ECharts } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  DashboardOverview,
  PlatformStats,
  UsageSummary,
} from "@/types/api";

use([BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

const range = ref<"today" | "7d" | "30d">("7d");
const data = ref<DashboardOverview | null>(null);
const platformStats = ref<PlatformStats | null>(null);
const usage = ref<UsageSummary | null>(null);
const loading = ref(false);
const chartElement = ref<HTMLElement | null>(null);
let chart: ECharts | null = null;

const metrics = computed(() => [
  { label: "视频总数", value: data.value?.videos_total },
  { label: "发布总数", value: data.value?.publishes_total },
  { label: "总播放量", value: data.value?.views_total, needsPlatformData: true },
  { label: "总互动量", value: data.value?.interactions_total, needsPlatformData: true },
  { label: "待回复评论", value: data.value?.pending_comments },
]);

function metricValue(value: number | undefined, needsPlatformData = false) {
  if (!data.value || (needsPlatformData && data.value.data_mode === "empty")) return "—";
  return value?.toLocaleString("zh-CN") ?? "—";
}

function platformLabel(platform: string) {
  return { douyin: "抖音", kuaishou: "快手", wechat: "视频号" }[platform] || platform;
}

function usageLabel(type: string) {
  return { video: "视频生成", publish: "平台分发", llm: "AI 文案" }[type] || type;
}

function renderChart() {
  if (!chartElement.value || platformStats.value?.data_mode !== "live") return;
  chart ??= init(chartElement.value);
  const items = platformStats.value.items;
  chart.setOption({
    animationDuration: 360,
    color: ["#087d77", "#2c65a7"],
    grid: { left: 8, right: 8, top: 34, bottom: 6, containLabel: true },
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, textStyle: { color: "#667b8a", fontSize: 11 } },
    xAxis: {
      type: "category",
      data: items.map((item) => platformLabel(item.platform)),
      axisLine: { lineStyle: { color: "#d8e2e7" } },
      axisTick: { show: false },
      axisLabel: { color: "#667b8a" },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#667b8a" },
      splitLine: { lineStyle: { color: "#eaf0f3" } },
    },
    series: [
      { name: "播放", type: "bar", barMaxWidth: 24, data: items.map((item) => item.views) },
      {
        name: "互动",
        type: "bar",
        barMaxWidth: 24,
        data: items.map((item) => item.interactions),
      },
    ],
  });
  chart.resize();
}

async function load() {
  loading.value = true;
  try {
    const [overviewResponse, platformResponse, usageResponse] = await Promise.all([
      api.get<DashboardOverview>("/dashboard/overview", { params: { range: range.value } }),
      api.get<PlatformStats>("/dashboard/platform-stats", { params: { range: range.value } }),
      api.get<UsageSummary>("/dashboard/usage"),
    ]);
    data.value = overviewResponse.data;
    platformStats.value = platformResponse.data;
    usage.value = usageResponse.data;
    await nextTick();
    renderChart();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "看板加载失败") });
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  load();
  window.addEventListener("resize", renderChart);
});
onBeforeUnmount(() => {
  window.removeEventListener("resize", renderChart);
  chart?.dispose();
});
</script>

<template>
  <ZyTopBar title="数据看板" />
  <main class="page page--detail dashboard-page">
    <van-tabs v-model:active="range" type="card" @change="load">
      <van-tab name="today" title="今日" />
      <van-tab name="7d" title="7 天" />
      <van-tab name="30d" title="30 天" />
    </van-tabs>

    <van-skeleton v-if="loading" :row="8" />
    <template v-else>
      <section class="metrics surface" aria-label="核心指标">
        <div v-for="metric in metrics" :key="metric.label">
          <span>{{ metric.label }}</span>
          <strong>{{ metricValue(metric.value, metric.needsPlatformData) }}</strong>
        </div>
      </section>

      <section class="trend surface">
        <div>
          <h2 class="section-title">平台表现</h2>
          <span>来源于平台官方数据接口</span>
        </div>
        <div
          v-if="platformStats?.data_mode === 'live'"
          ref="chartElement"
          class="platform-chart"
          role="img"
          aria-label="各平台播放与互动柱状图"
        />
        <div v-else class="empty-chart">
          <van-icon name="bar-chart-o" />
          <p>发布内容并完成平台数据同步后显示</p>
        </div>
        <div class="platform-table">
          <div v-for="item in platformStats?.items || []" :key="item.platform">
            <strong>{{ platformLabel(item.platform) }}</strong>
            <span>{{ item.publishes }} 次发布</span>
            <span>{{ platformStats?.data_mode === "live" ? `${item.views} 播放` : "— 播放" }}</span>
          </div>
        </div>
      </section>

      <section class="usage surface">
        <h2 class="section-title">本月用量</h2>
        <p>
          已使用
          <strong>{{ usage?.used_quota ?? data?.used_quota ?? "—" }}</strong>
          / {{ usage?.monthly_quota ?? data?.monthly_quota ?? "—" }} 次
        </p>
        <van-progress
          :percentage="
            usage?.monthly_quota
              ? Math.min(100, (usage.used_quota / usage.monthly_quota) * 100)
              : 0
          "
          :show-pivot="false"
          color="var(--zy-color-brand)"
        />
        <div v-if="usage?.items.length" class="usage-list">
          <div v-for="item in usage.items" :key="item.type">
            <span>{{ usageLabel(item.type) }}</span>
            <strong>{{ item.count }} 次</strong>
          </div>
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.dashboard-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
  max-width: 840px;
  margin: 0 auto;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  overflow: hidden;
}

.metrics > div {
  min-height: 88px;
  padding: 16px;
  border-right: 1px solid var(--zy-color-line);
  border-bottom: 1px solid var(--zy-color-line);
}

.metrics > div:nth-child(2n) {
  border-right: 0;
}

.metrics span,
.trend > div:first-child span {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.metrics strong {
  display: block;
  margin-top: 6px;
  color: var(--zy-color-ink);
  font-size: 24px;
  line-height: 30px;
}

.trend,
.usage {
  padding: 16px;
}

.trend > div:first-child {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}

.platform-chart,
.empty-chart {
  height: 230px;
  margin-top: 14px;
}

.empty-chart {
  display: grid;
  align-content: center;
  border: 1px dashed var(--zy-color-line);
  border-radius: var(--zy-radius-sm);
  color: var(--zy-color-muted);
  text-align: center;
}

.empty-chart .van-icon {
  font-size: 30px;
}

.empty-chart p {
  margin: 8px 0 0;
  font-size: 12px;
}

.platform-table {
  display: grid;
  margin-top: 12px;
  border-top: 1px solid var(--zy-color-line);
}

.platform-table > div {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--zy-color-line);
}

.platform-table strong {
  color: var(--zy-color-ink);
}

.platform-table span {
  color: var(--zy-color-muted);
  font-size: 11px;
}

.usage p {
  margin: 12px 0 10px;
  color: var(--zy-color-muted);
}

.usage > p strong {
  color: var(--zy-color-ink);
  font-size: 18px;
}

.usage-list {
  display: grid;
  gap: 8px;
  margin-top: 14px;
}

.usage-list > div {
  display: flex;
  justify-content: space-between;
}

.usage-list span {
  color: var(--zy-color-muted);
  font-size: 12px;
}

.usage-list strong {
  color: var(--zy-color-ink);
  font-size: 12px;
}

@media (min-width: 720px) {
  .metrics {
    grid-template-columns: repeat(5, 1fr);
  }

  .metrics > div {
    border-right: 1px solid var(--zy-color-line);
  }

  .metrics > div:last-child {
    border-right: 0;
  }
}
</style>
