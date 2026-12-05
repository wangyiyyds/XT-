<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import ZyTopBar from "@/components/ZyTopBar.vue";

const route = useRoute();
const isPrivacy = computed(() => route.params.type === "privacy");
</script>

<template>
  <ZyTopBar :title="isPrivacy ? '隐私政策' : '用户协议'" />
  <main class="page page--detail legal-page">
    <section class="surface">
      <h1>{{ isPrivacy ? "隐私政策（开发占位）" : "用户协议（开发占位）" }}</h1>
      <p>
        当前尚未提供经过法务确认的正式文本。本页用于保证注册流程能够明确访问协议入口，
        上线前必须替换为运营主体审核通过的完整版本。
      </p>
      <p v-if="isPrivacy">
        平台将处理手机号、内容草稿、第三方账号授权信息及互动数据。生产环境必须说明收集目的、
        保存期限、用户权利、注销流程和联系渠道，并对第三方 Token 加密存储。
      </p>
      <p v-else>
        正式协议应说明账号规则、AI 生成内容责任、第三方平台授权、服务可用性、知识产权、
        禁止内容、终止与争议解决等事项。
      </p>
    </section>
  </main>
</template>

<style scoped>
.legal-page section {
  max-width: 720px;
  margin: 0 auto;
  padding: 20px;
}

.legal-page h1 {
  margin: 0 0 16px;
  color: var(--zy-color-ink);
  font-size: 22px;
}

.legal-page p {
  color: var(--zy-color-text);
  line-height: 1.8;
}
</style>
