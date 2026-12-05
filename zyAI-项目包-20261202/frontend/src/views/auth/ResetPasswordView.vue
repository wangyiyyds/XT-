<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage, setAccessToken } from "@/api/client";

const router = useRouter();
const phone = ref("");
const code = ref("");
const newPassword = ref("");
const confirmPassword = ref("");
const showPasswords = ref(false);
const sendingCode = ref(false);
const resetting = ref(false);
const countdown = ref(0);
const devCode = ref("");
let timer: number | undefined;

const phoneValid = computed(() => /^1[3-9]\d{9}$/.test(phone.value));
const codeValid = computed(() => /^\d{6}$/.test(code.value));
const passwordValid = computed(
  () =>
    newPassword.value.length >= 8 &&
    /[A-Za-z]/.test(newPassword.value) &&
    /\d/.test(newPassword.value),
);
const canSubmit = computed(
  () =>
    phoneValid.value &&
    codeValid.value &&
    passwordValid.value &&
    newPassword.value === confirmPassword.value &&
    !resetting.value,
);

function beginCountdown(seconds: number) {
  countdown.value = seconds;
  window.clearInterval(timer);
  timer = window.setInterval(() => {
    countdown.value -= 1;
    if (countdown.value <= 0) window.clearInterval(timer);
  }, 1000);
}

async function sendCode() {
  if (!phoneValid.value || sendingCode.value || countdown.value > 0) return;
  sendingCode.value = true;
  try {
    const { data } = await api.post("/auth/sms-code", {
      phone: phone.value,
      purpose: "reset_password",
    });
    devCode.value = data.dev_code || "";
    beginCountdown(data.cooldown_seconds || 60);
    showToast("如果账号存在，验证码将发送到该手机号");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "验证码发送失败") });
  } finally {
    sendingCode.value = false;
  }
}

async function submit() {
  if (!canSubmit.value) return;
  resetting.value = true;
  try {
    await api.post("/auth/password/reset", {
      phone: phone.value,
      code: code.value,
      new_password: newPassword.value,
    });
    setAccessToken(null);
    showToast("密码已重置，请使用新密码登录");
    await router.replace({ name: "login" });
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "密码重置失败") });
  } finally {
    resetting.value = false;
  }
}

onBeforeUnmount(() => window.clearInterval(timer));
</script>

<template>
  <main class="reset-page">
    <section class="reset-brand" aria-label="先霆招生获客系统">
      <h1>先霆招生获客系统</h1>
    </section>

    <van-form
      class="reset-form"
      validate-first
      aria-labelledby="reset-title"
      @submit="submit"
    >
      <header class="reset-form__header">
        <span>账号安全</span>
        <h2 id="reset-title">重置登录密码</h2>
        <p>验证注册手机号后设置新密码，旧设备会立即退出登录。</p>
      </header>
      <van-field
        v-model="phone"
        name="phone"
        type="tel"
        label="手机号"
        placeholder="请输入注册手机号"
        maxlength="11"
        autocomplete="tel"
        :rules="[{ pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确' }]"
      />
      <van-field
        v-model="code"
        name="code"
        type="digit"
        label="验证码"
        placeholder="请输入 6 位验证码"
        maxlength="6"
        autocomplete="one-time-code"
        :rules="[{ pattern: /^\d{6}$/, message: '请输入 6 位验证码' }]"
      >
        <template #button>
          <van-button
            class="code-button"
            size="small"
            type="primary"
            plain
            native-type="button"
            :loading="sendingCode"
            :disabled="!phoneValid || countdown > 0"
            @click="sendCode"
          >
            {{ countdown > 0 ? `${countdown}s` : "获取验证码" }}
          </van-button>
        </template>
      </van-field>
      <div v-if="devCode" class="dev-code" role="status">
        <van-icon name="warning-o" />
        本地演示验证码：<strong>{{ devCode }}</strong>。生产环境不会显示。
      </div>
      <van-field
        v-model="newPassword"
        name="new-password"
        :type="showPasswords ? 'text' : 'password'"
        label="新密码"
        placeholder="至少 8 位，包含字母与数字"
        maxlength="72"
        autocomplete="new-password"
        :error-message="newPassword && !passwordValid ? '至少 8 位，并包含字母与数字' : ''"
      />
      <van-field
        v-model="confirmPassword"
        name="confirm-password"
        :type="showPasswords ? 'text' : 'password'"
        label="确认密码"
        placeholder="请再次输入新密码"
        maxlength="72"
        autocomplete="new-password"
        :error-message="
          confirmPassword && confirmPassword !== newPassword ? '两次输入的密码不一致' : ''
        "
      >
        <template #right-icon>
          <button
            class="password-toggle"
            type="button"
            :aria-label="showPasswords ? '隐藏密码' : '显示密码'"
            @click="showPasswords = !showPasswords"
          >
            <van-icon :name="showPasswords ? 'eye-o' : 'closed-eye'" />
          </button>
        </template>
      </van-field>

      <div class="reset-form__action">
        <van-button
          type="primary"
          native-type="submit"
          block
          round
          :loading="resetting"
          loading-text="正在重置密码"
          :disabled="!canSubmit"
        >
          确认重置密码
        </van-button>
      </div>
    </van-form>

    <p class="reset-back">
      已经想起密码？
      <RouterLink :to="{ name: 'login' }">返回登录</RouterLink>
    </p>
  </main>
</template>

<style scoped>
.reset-page {
  min-height: 100vh;
  min-height: 100svh;
  padding: calc(clamp(48px, 8vh, 88px) + env(safe-area-inset-top)) var(--zy-space-page)
    calc(30px + env(safe-area-inset-bottom));
  background-color: #00143d;
  background-image:
    linear-gradient(180deg, rgba(0, 12, 44, 0.06), rgba(0, 12, 44, 0.22)),
    url("../../assets/login-background.jpg");
  background-repeat: no-repeat;
  background-position: center top;
  background-size: cover;
}

.reset-brand,
.reset-form,
.reset-back {
  width: min(100%, 430px);
  margin-inline: auto;
}

.reset-brand {
  margin-bottom: clamp(108px, 18vh, 220px);
  text-align: center;
}

.reset-brand h1 {
  margin: 0;
  color: #7debf2;
  font-size: clamp(27px, 7vw, 36px);
  font-weight: 700;
  line-height: 1.3;
  text-shadow: 0 2px 18px rgba(44, 217, 238, 0.42);
}

.reset-form {
  padding: 22px 24px 24px;
  border: 1px solid rgba(74, 208, 244, 0.52);
  border-radius: 20px;
  background: rgba(2, 25, 66, 0.86);
  box-shadow:
    0 18px 48px rgba(0, 6, 30, 0.38),
    inset 0 1px 0 rgba(255, 255, 255, 0.08);
  overflow: hidden;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.reset-form__header {
  margin-bottom: 5px;
  padding: 0 4px 14px;
}

.reset-form__header span {
  color: #69ece1;
  font-size: 12px;
  font-weight: 750;
  letter-spacing: 0.08em;
}

.reset-form__header h2 {
  margin: 6px 0 5px;
  color: #fff;
  font-size: 24px;
  line-height: 1.25;
}

.reset-form__header p {
  margin: 0;
  color: rgba(220, 234, 248, 0.7);
  font-size: 12px;
  line-height: 1.6;
}

.reset-form :deep(.van-cell) {
  padding: 15px 4px;
  color: #fff;
  background: transparent;
}

.reset-form :deep(.van-cell::after) {
  right: 4px;
  left: 4px;
  border-bottom-color: rgba(145, 200, 226, 0.24);
}

.reset-form :deep(.van-field__label) {
  width: 74px;
  color: #fff;
  font-weight: 700;
}

.reset-form :deep(.van-field__control) {
  color: #fff;
}

.reset-form :deep(.van-field__control::placeholder) {
  color: rgba(212, 226, 244, 0.56);
}

.reset-form :deep(.van-field__error-message) {
  color: #ffaaa6;
}

.reset-form :deep(.code-button) {
  min-width: 88px;
  color: #79dfe8;
  border-color: rgba(105, 236, 225, 0.62);
  background: rgba(42, 89, 126, 0.24);
  font-weight: 700;
}

.reset-form__action {
  padding: 22px 4px 2px;
}

.reset-form__action :deep(.van-button--primary) {
  height: 48px;
  color: #02183d;
  border-color: transparent;
  background: linear-gradient(90deg, #63bff7 0%, #69ece1 100%);
  box-shadow: 0 8px 22px rgba(42, 203, 232, 0.24);
  font-weight: 750;
}

.reset-form__action :deep(.van-button--disabled) {
  opacity: 0.52;
}

.dev-code {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--zy-color-warning-soft);
  color: var(--zy-color-warning);
  font-size: 12px;
}

.password-toggle {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin: -10px -8px;
  padding: 0;
  border: 0;
  background: transparent;
  color: rgba(255, 255, 255, 0.68);
  cursor: pointer;
}

.reset-back {
  margin-top: 20px;
  margin-bottom: 0;
  color: rgba(255, 255, 255, 0.78);
  text-align: center;
  font-size: 15px;
  text-shadow: 0 2px 8px rgba(0, 10, 35, 0.55);
}

.reset-back a {
  color: #6ce6f2;
  font-weight: 700;
  text-decoration: none;
}

@media (max-width: 360px) {
  .reset-page {
    padding-right: 14px;
    padding-left: 14px;
  }

  .reset-form {
    padding-right: 18px;
    padding-left: 18px;
  }

  .reset-form :deep(.van-field__label) {
    width: 68px;
  }
}
</style>
