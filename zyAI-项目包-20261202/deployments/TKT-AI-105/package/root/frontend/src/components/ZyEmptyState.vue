<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string;
    description: string;
    actionLabel?: string;
    icon?: string;
  }>(),
  { actionLabel: "", icon: "records-o" },
);

const emit = defineEmits<{ action: [] }>();
</script>

<template>
  <div class="empty-state" role="status">
    <span class="empty-state__icon"><van-icon :name="icon" /></span>
    <h2>{{ title }}</h2>
    <p>{{ description }}</p>
    <van-button
      v-if="actionLabel"
      type="primary"
      block
      round
      @click="emit('action')"
    >
      {{ actionLabel }}
    </van-button>
  </div>
</template>

<style scoped>
.empty-state {
  max-width: 320px;
  margin: 0 auto;
  padding: 32px 20px;
  text-align: center;
}

.empty-state__icon {
  display: grid;
  width: 52px;
  height: 52px;
  margin: 0 auto 16px;
  border-radius: 16px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 28px;
  place-items: center;
}

.empty-state h2 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 17px;
  line-height: 24px;
}

.empty-state p {
  margin: 8px 0 20px;
  color: var(--zy-color-muted);
  font-size: 13px;
  line-height: 20px;
}
</style>
