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
  OWN-WORLD: 冷雾灰背景、墨蓝文字、信号青动作；使用线路站点作为品牌记忆。
  STORY: 用户确认产品用途，安全登录，并回到原任务。
  FIRST VIEWPORT: 品牌线路标识、价值句、单一登录表单与注册入口。
  FORM: 内容线路图登录入口，Operate 模式，方向种子 a92ef871。
  -->
  <main class="auth-page">
    <section class="auth-brand" aria-labelledby="login-title">
      <div class="brand-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <p>智营AI</p>
      <h1 id="login-title">让每条内容都知道下一站</h1>
      <span>选题、文案、视频、分发与互动，集中在一条可追踪的生产线上。</span>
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
    <p class="auth-legal">
      登录即表示你已阅读并同意
      <RouterLink to="/legal/terms">用户协议</RouterLink>
      与
      <RouterLink to="/legal/privacy">隐私政策</RouterLink>
    </p>
  </main>
</template>

<style scoped>
.auth-page {
  min-height: 100vh;
  padding: calc(40px + env(safe-area-inset-top)) var(--zy-space-page) 28px;
}

.auth-brand {
  max-width: 390px;
  margin: 0 auto 28px;
}

.auth-brand > p {
  margin: 12px 0 4px;
  color: var(--zy-color-brand);
  font-size: 14px;
  font-weight: 700;
}

.auth-brand h1 {
  max-width: 10em;
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 28px;
  font-weight: 700;
  line-height: 36px;
  letter-spacing: -0.03em;
}

.auth-brand > span {
  display: block;
  max-width: 340px;
  margin-top: 12px;
  color: var(--zy-color-muted);
  font-size: 14px;
  line-height: 22px;
}

.brand-mark {
  display: flex;
  gap: 0;
  align-items: center;
  width: 92px;
  height: 20px;
}

.brand-mark::before,
.brand-mark::after {
  flex: 1;
  height: 2px;
  background: var(--zy-color-line);
  content: "";
}

.brand-mark span {
  width: 12px;
  height: 12px;
  margin: 0 4px;
  border: 3px solid var(--zy-color-bg);
  border-radius: 50%;
  background: var(--zy-color-brand);
  box-shadow: 0 0 0 2px var(--zy-color-brand);
}

.brand-mark span:first-child {
  background: var(--zy-color-success);
  box-shadow: 0 0 0 2px var(--zy-color-success);
}

.brand-mark span:last-child {
  border: 2px solid var(--zy-color-line);
  background: var(--zy-color-surface);
  box-shadow: none;
}

.auth-form {
  max-width: 430px;
  margin: 0 auto;
  overflow: hidden;
}

.auth-form__action {
  padding: 20px 16px 16px;
}

.auth-password-toggle {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin: -10px -8px;
  padding: 0;
  color: inherit;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.auth-switch,
.auth-legal {
  max-width: 430px;
  margin-right: auto;
  margin-left: auto;
  text-align: center;
}

.auth-switch {
  margin-top: 22px;
  color: var(--zy-color-text);
}

.auth-switch a {
  font-weight: 600;
  text-decoration: none;
}

.auth-legal {
  margin-top: 20px;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 20px;
}
</style>
