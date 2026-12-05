<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import { errorMessage } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

const router = useRouter();
const route = useRoute();
const auth = useAuthStore();
const phone = ref("");
const password = ref("");
const loading = ref(false);
const showPassword = ref(false);

const phoneValid = computed(() => /^1[3-9]\d{9}$/.test(phone.value));
const canSubmit = computed(() => phoneValid.value && password.value.length >= 8 && !loading.value);

async function submit() {
  if (!canSubmit.value) return;
  loading.value = true;
  try {
    await auth.login(phone.value, password.value);
    const redirect = typeof route.query.redirect === "string" ? route.query.redirect : "/workspace";
    await router.replace(redirect);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "手机号或密码错误") });
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <!--
  THESIS: 登录是进入内容生产线路的闸机，而不是数据看板。
  OWN-WORLD: 冷雾灰背景、墨蓝文字、信号青动作；使用居中的系统名称建立品牌识别。
  STORY: 用户确认产品用途，安全登录，并回到原任务。
  FIRST VIEWPORT: 居中的系统名称、单一登录表单与注册入口。
  FORM: 精简登录入口，Operate 模式，方向种子 a92ef871。
  -->
  <main class="auth-page">
    <section class="auth-brand" aria-labelledby="login-title">
      <h1 id="login-title">先霆招生获客系统</h1>
    </section>

    <van-form class="auth-form surface" validate-first @submit="submit">
      <van-field
        v-model="phone"
        name="phone"
        type="tel"
        label="手机号"
        placeholder="请输入 11 位手机号"
        maxlength="11"
        autocomplete="tel"
        :rules="[{ pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确' }]"
      />
      <van-field
        v-model="password"
        name="password"
        :type="showPassword ? 'text' : 'password'"
        label="密码"
        placeholder="请输入密码"
        autocomplete="current-password"
        :rules="[{ required: true, message: '请输入密码' }]"
      >
        <template #right-icon>
          <button
            class="auth-password-toggle"
            type="button"
            :aria-label="showPassword ? '隐藏密码' : '显示密码'"
            @click="showPassword = !showPassword"
          >
            <van-icon :name="showPassword ? 'eye-o' : 'closed-eye'" />
          </button>
        </template>
      </van-field>
      <div class="auth-form__assist">
        <RouterLink :to="{ name: 'reset-password' }">忘记密码？</RouterLink>
      </div>
      <div class="auth-form__action">
        <van-button
          type="primary"
          native-type="submit"
          block
          round
          :loading="loading"
          loading-text="正在登录"
          :disabled="!canSubmit"
        >
          登录并进入工作台
        </van-button>
      </div>
    </van-form>

    <p class="auth-switch">
      还没有账号？
      <RouterLink :to="{ name: 'register' }">注册代理账号</RouterLink>
    </p>
  </main>
</template>

<style scoped>
.auth-page {
  min-height: 100vh;
  min-height: 100svh;
  padding: calc(clamp(64px, 10vh, 112px) + env(safe-area-inset-top)) var(--zy-space-page) 28px;
  background-color: #00143d;
  background-image:
    linear-gradient(180deg, rgba(0, 12, 44, 0.08), rgba(0, 12, 44, 0.2)),
    url("../../assets/login-background.jpg");
  background-repeat: no-repeat;
  background-position: center top;
  background-size: cover;
}

.auth-brand {
  max-width: 430px;
  margin: 0 auto clamp(240px, 34vh, 460px);
  text-align: center;
  transform: translateY(60px);
}

.auth-brand h1 {
  margin: 0;
  color: #7debf2;
  font-size: clamp(28px, 5vw, 36px);
  font-weight: 700;
  line-height: 1.3;
  text-shadow: 0 2px 18px rgba(44, 217, 238, 0.42);
}

.auth-form {
  max-width: 430px;
  margin: 0 auto;
  border: 1px solid rgba(74, 208, 244, 0.46);
  border-radius: 20px;
  background: rgba(2, 25, 66, 0.82);
  box-shadow:
    0 18px 48px rgba(0, 6, 30, 0.38),
    inset 0 1px 0 rgba(255, 255, 255, 0.08);
  overflow: hidden;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.auth-form :deep(.van-cell) {
  padding: 16px 20px;
  color: #ffffff;
  background: transparent;
}

.auth-form :deep(.van-cell::after) {
  border-bottom-color: rgba(145, 200, 226, 0.24);
}

.auth-form :deep(.van-field__label) {
  color: #ffffff;
  font-weight: 700;
}

.auth-form :deep(.van-field__control) {
  color: #ffffff;
}

.auth-form :deep(.van-field__control::placeholder) {
  color: rgba(212, 226, 244, 0.62);
}

.auth-form :deep(.van-field__control:-webkit-autofill) {
  box-shadow: 0 0 0 1000px rgba(6, 34, 79, 0.92) inset;
  -webkit-text-fill-color: #ffffff;
}

.auth-form__action {
  padding: 24px 20px 20px;
}

.auth-form :deep(.van-button--primary) {
  color: #02183d;
  border-color: transparent;
  background: linear-gradient(90deg, #63bff7 0%, #69ece1 100%);
  box-shadow: 0 8px 22px rgba(42, 203, 232, 0.24);
  font-weight: 700;
}

.auth-password-toggle {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin: -10px -8px;
  padding: 0;
  color: rgba(255, 255, 255, 0.68);
  border: 0;
  background: transparent;
  cursor: pointer;
}

.auth-form__assist {
  display: flex;
  justify-content: flex-end;
  padding: 2px 20px 0;
  font-size: 13px;
}

.auth-form__assist a {
  color: #6ce6f2;
  font-weight: 650;
}

.auth-switch {
  max-width: 430px;
  margin-top: 24px;
  margin-right: auto;
  margin-left: auto;
  color: rgba(255, 255, 255, 0.78);
  font-size: 16px;
  text-align: center;
  text-shadow: 0 2px 8px rgba(0, 10, 35, 0.55);
}

.auth-switch a {
  color: #6ce6f2;
  font-weight: 600;
  text-decoration: none;
}
</style>
