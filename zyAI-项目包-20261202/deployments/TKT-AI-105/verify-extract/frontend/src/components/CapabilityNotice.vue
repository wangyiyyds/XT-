<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string;
    description: string;
    tone?: "info" | "warning" | "danger";
    actionLabel?: string;
  }>(),
  { tone: "info", actionLabel: "" },
);

const emit = defineEmits<{ action: [] }>();
</script>

<template>
  <section class="capability-notice" :class="`is-${tone}`">
    <van-icon
      :name="tone === 'danger' ? 'warning-o' : tone === 'warning' ? 'clock-o' : 'info-o'"
    />
    <div>
      <h2>{{ title }}</h2>
      <p>{{ description }}</p>
      <button v-if="actionLabel" type="button" @click="emit('action')">
        {{ actionLabel }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.capability-notice {
  display: grid;
  grid-template-columns: 22px 1fr;
  gap: 10px;
  padding: 14px;
  border-radius: var(--zy-radius-md);
  background: #eaf2fb;
  color: var(--zy-color-info);
}

.capability-notice.is-warning {
  background: var(--zy-color-warning-soft);
  color: var(--zy-color-warning);
}

.capability-notice.is-danger {
  background: var(--zy-color-danger-soft);
  color: var(--zy-color-danger);
}

.capability-notice > .van-icon {
  margin-top: 2px;
  font-size: 19px;
}

.capability-notice h2 {
  margin: 0;
  font-size: 14px;
  line-height: 22px;
}

.capability-notice p {
  margin: 4px 0 0;
  color: var(--zy-color-text);
  font-size: 12px;
  line-height: 19px;
}

.capability-notice button {
  min-width: 44px;
  min-height: 44px;
  margin: 8px 0 -4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font-weight: 600;
}
</style>
