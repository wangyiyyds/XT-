<script setup lang="ts">
import { useRouter } from "vue-router";
import ZyEmptyState from "@/components/ZyEmptyState.vue";

const router = useRouter();
</script>

<template>
  <main class="page page--detail not-found">
    <div class="surface">
      <ZyEmptyState
        title="页面不存在"
        description="链接可能已失效，返回工作台继续操作。"
        action-label="返回工作台"
        icon="warning-o"
        @action="router.replace('/workspace')"
      />
    </div>
  </main>
</template>

<style scoped>
.not-found {
  display: grid;
  place-items: center;
}

.not-found > div {
  width: 100%;
  max-width: 430px;
}
</style>
