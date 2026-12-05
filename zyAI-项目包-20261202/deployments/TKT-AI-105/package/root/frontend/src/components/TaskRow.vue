<script setup lang="ts">
import type { AttentionTask } from "@/types/api";

defineProps<{ task: AttentionTask }>();
</script>

<template>
  <RouterLink :to="task.route" class="task-row" :class="`is-${task.state}`">
    <span class="task-row__state" aria-hidden="true" />
    <span class="task-row__body">
      <strong>{{ task.title }}</strong>
      <span>{{ task.stage }} · {{ task.status_text }}</span>
    </span>
    <van-icon name="arrow" aria-hidden="true" />
  </RouterLink>
</template>

<style scoped>
.task-row {
  display: grid;
  grid-template-columns: 10px 1fr 24px;
  gap: 12px;
  align-items: center;
  min-height: 68px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--zy-color-line);
  color: inherit;
  text-decoration: none;
}

.task-row:last-child {
  border-bottom: 0;
}

.task-row.is-current {
  background: var(--zy-color-brand-soft);
}

.task-row__state {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--zy-color-brand);
}

.task-row.is-waiting .task-row__state {
  background: var(--zy-color-warning);
}

.task-row.is-blocked .task-row__state {
  border-radius: 2px;
  background: var(--zy-color-danger);
  transform: rotate(45deg);
}

.task-row__body {
  min-width: 0;
}

.task-row__body strong,
.task-row__body span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-row__body strong {
  color: var(--zy-color-ink);
  font-size: 14px;
  line-height: 22px;
}

.task-row__body span {
  margin-top: 2px;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 18px;
}

.task-row > .van-icon {
  color: var(--zy-color-muted);
  font-size: 18px;
}
</style>
