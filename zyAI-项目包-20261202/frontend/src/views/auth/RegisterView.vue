<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { useRouter } from "vue-router";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import { useAuthStore } from "@/stores/auth";

const router = useRouter();
const auth = useAuthStore();
const step = ref<1 | 2 | 3>(1);
const phone = ref("");
const code = ref("");
const password = ref("");
const nickname = ref("");
const privacyAgreed = ref(false);
const loading = ref(false);
const sendingCode = ref(false);
const countdown = ref(0);
const devCode = ref("");
let timer: number | undefined;

const phoneValid = computed(() => /^1[3-9]\d{9}$/.test(phone.value));
const passwordValid = computed(
  () =>
    password.value.length >= 8 &&
    /[A-Za-z]/.test(password.value) &&
    /\d/.test(password.value),
);
const canNext = computed(() => phoneValid.value && /^\d{6}$/.test(code.value));
const canSubmit = computed(
  () => passwordValid.value && nickname.value.trim().length > 0 && privacyAgreed.value,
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
      purpose: "register",
    });
    devCode.value = data.dev_code || "";
    beginCountdown(data.cooldown_seconds || 60);
    showToast("验证码已发送");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "验证码发送失败") });
  } finally {
    sendingCode.value = false;
  }
}

async function submit() {
  if (!canSubmit.value) return;
  loading.value = true;
  try {
    const result = await auth.register({
      phone: phone.value,
      code: code.value,
      password: password.value,
      nickname: nickname.value.trim(),
      privacy_agreed: privacyAgreed.value,
    });
    if ("access_token" in result) {
      await router.replace({ name: "workspace" });
      return;
    }
    step.value = 3;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "注册失败") });
  } finally {
    loading.value = false;
  }
}

onBeforeUnmount(() => window.clearInterval(timer));
</script>

<template>
  <ZyTopBar title="注册代理账号" />
  <main class="register-page page--detail">
    <div v-if="step < 3" class="register-steps" aria-label="注册申请进度">
      <span :class="{ active: step === 1, done: step > 1 }">1 验证手机号</span>
      <i aria-hidden="true" />
      <span :class="{ active: step === 2 }">2 提交申请</span>
    </div>

    <section v-if="step === 1" class="register-panel surface">
      <h1>先确认你的手机号</h1>
      <p>用于登录与必要的账号安全通知。</p>
      <van-field
        v-model="phone"
        type="tel"
        label="手机号"
        placeholder="请输入 11 位手机号"
        maxlength="11"
        autocomplete="tel"
      />
      <van-field
        v-model="code"
        type="digit"
        label="验证码"
        placeholder="6 位验证码"
        maxlength="6"
        autocomplete="one-time-code"
      >
        <template #button>
          <van-button
            size="small"
            type="primary"
            plain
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
      <div class="register-panel__action">
        <van-button type="primary" block round :disabled="!canNext" @click="step = 2">
          下一步
        </van-button>
      </div>
    </section>

    <section v-else-if="step === 2" class="register-panel surface">
      <h1>填写注册申请</h1>
      <p>设置登录信息并提交申请，管理员审核通过后方可登录。</p>
      <van-field
        v-model="nickname"
        label="昵称"
        placeholder="例如：新桥内容工作室"
        maxlength="50"
        autocomplete="nickname"
      />
      <van-field
        v-model="password"
        type="password"
        label="密码"
        placeholder="至少 8 位，包含字母与数字"
        maxlength="72"
        autocomplete="new-password"
        :error-message="password && !passwordValid ? '至少 8 位，并包含字母与数字' : ''"
      />
      <label class="agreement">
        <van-checkbox v-model="privacyAgreed" shape="square" />
        <span>
          我已阅读并同意
          <RouterLink to="/legal/terms">用户协议</RouterLink>
          和
          <RouterLink to="/legal/privacy">隐私政策</RouterLink>
        </span>
      </label>
      <div class="register-panel__action button-row">
        <van-button plain round @click="step = 1">上一步</van-button>
        <van-button
          type="primary"
          round
          :loading="loading"
          :disabled="!canSubmit"
          @click="submit"
        >
          提交注册申请
        </van-button>
      </div>
    </section>

    <section v-else class="register-panel application-result surface" role="status">
      <van-icon name="passed" aria-hidden="true" />
      <h1>注册申请已提交</h1>
      <p>管理员审核通过后，你可以使用刚才设置的手机号和密码登录。</p>
      <div class="register-panel__action">
        <van-button type="primary" block round :to="{ name: 'login' }">返回登录</van-button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.register-page {
  min-height: calc(100vh - 56px);
  padding: 24px var(--zy-space-page);
}

.register-steps {
  display: grid;
  grid-template-columns: 1fr 40px 1fr;
  align-items: center;
  max-width: 430px;
  margin: 0 auto 24px;
  color: var(--zy-color-muted);
  font-size: 12px;
  text-align: center;
}

.register-steps i {
  height: 1px;
  background: var(--zy-color-line);
}

.register-steps .active,
.register-steps .done {
  color: var(--zy-color-brand);
  font-weight: 600;
}

.register-panel {
  max-width: 430px;
  margin: 0 auto;
  overflow: hidden;
  padding-top: 20px;
}

.register-panel h1,
.register-panel > p {
  padding-right: 16px;
  padding-left: 16px;
}

.register-panel h1 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 20px;
  line-height: 28px;
}

.register-panel > p {
  margin: 6px 0 18px;
  color: var(--zy-color-muted);
  font-size: 13px;
}

.register-panel__action {
  padding: 20px 16px 16px;
}

.dev-code {
  display: flex;
  gap: 8px;
  margin: 12px 16px 0;
  padding: 10px 12px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-warning-soft);
  color: #754409;
  font-size: 12px;
  line-height: 18px;
}

.agreement {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 16px;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 19px;
}

.agreement :deep(.van-checkbox) {
  padding-top: 1px;
}

.application-result {
  padding-top: 32px;
  text-align: center;
}

.application-result > :deep(.van-icon) {
  color: var(--zy-color-success);
  font-size: 48px;
}

.application-result h1 {
  margin-top: 14px;
}

.application-result > p {
  max-width: 330px;
  margin-right: auto;
  margin-left: auto;
  line-height: 21px;
}
</style>
