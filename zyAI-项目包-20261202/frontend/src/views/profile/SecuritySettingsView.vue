<script setup lang="ts">
import { computed, ref } from "vue";
import { showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const currentPassword = ref("");
const newPassword = ref("");
const confirmPassword = ref("");
const saving = ref(false);
const showPasswords = ref(false);
const maskedPhone = computed(() =>
  auth.user?.phone.replace(/^(\d{3})\d{4}(\d{4})$/, "$1****$2"),
);
const valid = computed(() =>
  currentPassword.value.length >= 8 &&
  newPassword.value.length >= 8 &&
  /[A-Za-z]/.test(newPassword.value) &&
  /\d/.test(newPassword.value) &&
  newPassword.value === confirmPassword.value &&
  !saving.value,
);

async function save() {
  if (!valid.value) return;
  saving.value = true;
  try {
    await api.put("/auth/password", {
      current_password: currentPassword.value,
      new_password: newPassword.value,
    });
    currentPassword.value = "";
    newPassword.value = "";
    confirmPassword.value = "";
    showToast("密码修改成功");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "密码修改失败") });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ZyTopBar title="登录与安全" />
  <main class="page page--detail security-page">
    <section class="surface account-card">
      <span>当前登录账号</span>
      <strong>{{ maskedPhone }}</strong>
      <p>修改密码后，当前设备仍保持登录。</p>
    </section>

    <form class="surface password-form" @submit.prevent="save">
      <header>
        <h1>修改登录密码</h1>
        <button type="button" @click="showPasswords = !showPasswords">
          {{ showPasswords ? "隐藏密码" : "显示密码" }}
        </button>
      </header>
      <label>
        <span>当前密码</span>
        <input v-model="currentPassword" :type="showPasswords ? 'text' : 'password'" autocomplete="current-password" placeholder="输入当前登录密码" />
      </label>
      <label>
        <span>新密码</span>
        <input v-model="newPassword" :type="showPasswords ? 'text' : 'password'" autocomplete="new-password" placeholder="至少 8 位，包含字母和数字" />
      </label>
      <label>
        <span>确认新密码</span>
        <input v-model="confirmPassword" :type="showPasswords ? 'text' : 'password'" autocomplete="new-password" placeholder="再次输入新密码" />
        <small v-if="confirmPassword && newPassword !== confirmPassword">两次输入的新密码不一致</small>
      </label>
      <van-button block round type="primary" native-type="submit" :loading="saving" :disabled="!valid">
        保存新密码
      </van-button>
    </form>
  </main>
</template>

<style scoped>
.security-page{display:grid;gap:16px;max-width:620px;margin:0 auto}.account-card,.password-form{padding:18px}.account-card{display:grid;gap:5px}.account-card span,.account-card p{color:var(--zy-color-muted);font-size:12px}.account-card strong{font-size:20px}.account-card p{margin:2px 0 0}.password-form{display:grid;gap:15px}.password-form header{display:flex;align-items:center;justify-content:space-between}.password-form h1{margin:0;font-size:18px}.password-form header button{border:0;background:transparent;color:var(--zy-color-brand)}.password-form label{display:grid;gap:7px;font-size:13px;font-weight:600}.password-form input{width:100%;padding:12px;border:1px solid var(--zy-color-line);border-radius:9px;font:inherit}.password-form small{color:var(--van-danger-color);font-weight:400}
</style>
