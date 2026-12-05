<script setup lang="ts">
import { useRouter } from "vue-router";

const props = withDefaults(
  defineProps<{
    title: string;
    back?: boolean;
    backFallback?: string;
    actionLabel?: string;
  }>(),
  { back: true, actionLabel: "" },
);

const emit = defineEmits<{ action: [] }>();
const router = useRouter();

async function goBack() {
  const previousRoute = window.history.state?.back;
  if (typeof previousRoute === "string" && previousRoute.startsWith("/")) {
    router.back();
    return;
  }
  if (props.backFallback) {
    await router.replace(props.backFallback);
    return;
  }
  router.back();
}
</script>

<template>
  <header class="topbar">
    <button v-if="back" class="topbar__back" type="button" aria-label="返回" @click="goBack">
      <van-icon name="arrow-left" />
    </button>
    <div v-else class="topbar__spacer" aria-hidden="true" />
    <h1>{{ title }}</h1>
    <button
      v-if="actionLabel"
      class="topbar__action"
      type="button"
      @click="emit('action')"
    >
      {{ actionLabel }}
    </button>
    <div v-else class="topbar__spacer" aria-hidden="true" />
  </header>
</template>

<style scoped>
.topbar {
  position: sticky;
  z-index: 20;
  top: 0;
  display: grid;
  grid-template-columns: 44px 1fr 72px;
  align-items: center;
  min-height: calc(56px + env(safe-area-inset-top));
  padding: env(safe-area-inset-top) 8px 0;
  border-bottom: 1px solid var(--zy-color-line);
  background: var(--zy-color-bg);
  background: color-mix(in srgb, var(--zy-color-bg) 94%, transparent);
  backdrop-filter: blur(12px);
}

.topbar h1 {
  overflow: hidden;
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 17px;
  font-weight: 650;
  line-height: 24px;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar__back,
.topbar__action {
  min-width: 44px;
  min-height: 44px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--zy-color-ink);
}

.topbar__back {
  font-size: 22px;
}

.topbar__action {
  color: var(--zy-color-brand);
  font-size: 14px;
  font-weight: 600;
}
</style>
