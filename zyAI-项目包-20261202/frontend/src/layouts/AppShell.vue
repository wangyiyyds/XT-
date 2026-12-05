<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const active = computed(() => String(route.meta.tab || "workspace"));

function navigate(name: string) {
  router.push({ name });
}
</script>

<template>
  <main>
    <RouterView />
  </main>
  <van-tabbar
    :model-value="active"
    fixed
    safe-area-inset-bottom
    active-color="var(--zy-color-brand)"
    inactive-color="var(--zy-color-muted)"
    class="app-tabbar"
    aria-label="主导航"
  >
    <van-tabbar-item name="workspace" icon="cluster-o" @click="navigate('workspace')">
      工作台
    </van-tabbar-item>
    <van-tabbar-item name="content" icon="records-o" @click="navigate('content')">
      内容
    </van-tabbar-item>
    <van-tabbar-item name="interaction" icon="chat-o" @click="navigate('interaction')">
      互动
    </van-tabbar-item>
    <van-tabbar-item name="profile" icon="user-o" @click="navigate('profile')">
      我的
    </van-tabbar-item>
  </van-tabbar>
</template>

<style scoped>
.app-tabbar {
  height: calc(var(--zy-tabbar-height) + env(safe-area-inset-bottom));
  border-top: 1px solid var(--zy-color-line);
  box-shadow: none;
}

:deep(.van-tabbar-item--active) {
  position: relative;
  font-weight: 600;
}

:deep(.van-tabbar-item--active)::before {
  position: absolute;
  top: 0;
  width: 24px;
  height: 2px;
  border-radius: 0 0 2px 2px;
  background: var(--zy-color-brand);
  content: "";
}
</style>
