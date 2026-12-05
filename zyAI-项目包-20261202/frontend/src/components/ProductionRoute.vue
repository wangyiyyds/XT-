<script setup lang="ts">
import type { RouteStage } from "@/types/api";

withDefaults(
  defineProps<{
    stages: RouteStage[];
    compact?: boolean;
  }>(),
  { compact: false },
);

function stateIcon(state: RouteStage["state"]) {
  if (state === "completed") return "success";
  if (state === "blocked") return "cross";
  if (state === "skipped") return "minus";
  return "";
}
</script>

<template>
  <ol
    class="production-route"
    :class="{ 'production-route--compact': compact }"
    :style="{ gridTemplateColumns: `repeat(${stages.length}, minmax(0, 1fr))` }"
  >
    <li
      v-for="(stage, index) in stages"
      :key="stage.key"
      class="production-route__stage"
      :class="`is-${stage.state}`"
      :aria-label="`${stage.label}，${stage.status_text}`"
    >
      <div class="production-route__line" aria-hidden="true">
        <span v-if="index > 0" class="production-route__segment" />
        <span class="production-route__node">
          <van-icon v-if="stateIcon(stage.state)" :name="stateIcon(stage.state)" />
        </span>
      </div>
      <strong>{{ stage.label }}</strong>
      <span>{{ stage.status_text }}</span>
    </li>
  </ol>
</template>

<style scoped>
.production-route {
  display: grid;
  margin: 0;
  padding: 4px 0 0;
  list-style: none;
}

.production-route__stage {
  min-width: 0;
  color: var(--zy-color-muted);
  text-align: center;
}

.production-route__line {
  position: relative;
  display: flex;
  justify-content: center;
  height: 24px;
}

.production-route__segment {
  position: absolute;
  top: 8px;
  right: 50%;
  width: 100%;
  height: 2px;
  background: var(--zy-color-line);
}

.production-route__node {
  position: relative;
  z-index: 1;
  display: grid;
  width: 18px;
  height: 18px;
  border: 2px solid var(--zy-color-line);
  border-radius: 50%;
  background: var(--zy-color-surface);
  place-items: center;
  font-size: 10px;
}

.production-route strong,
.production-route__stage > span:last-child {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
}

.production-route strong {
  margin-top: 4px;
  color: var(--zy-color-text);
  font-size: 12px;
  line-height: 18px;
}

.production-route__stage > span:last-child {
  margin-top: 1px;
  font-size: 11px;
  line-height: 16px;
  white-space: nowrap;
}

.is-completed .production-route__node {
  border-color: var(--zy-color-success);
  background: var(--zy-color-success);
  color: #fff;
}

.is-completed .production-route__segment {
  background: var(--zy-color-success);
}

.is-current .production-route__node {
  border: 5px solid var(--zy-color-brand-soft);
  background: var(--zy-color-brand);
  box-shadow: 0 0 0 2px var(--zy-color-brand);
}

.is-current strong,
.is-current > span:last-child {
  color: var(--zy-color-brand);
  font-weight: 600;
}

.is-blocked .production-route__node {
  border-color: var(--zy-color-danger);
  border-radius: 4px;
  background: var(--zy-color-danger);
  color: #fff;
  transform: rotate(45deg);
}

.is-blocked .production-route__node .van-icon {
  transform: rotate(-45deg);
}

.is-blocked strong,
.is-blocked > span:last-child {
  color: var(--zy-color-danger);
}

.production-route--compact .production-route__stage > span:last-child {
  display: none;
}

@media (max-width: 374px) {
  .production-route strong {
    font-size: 11px;
  }
}
</style>
