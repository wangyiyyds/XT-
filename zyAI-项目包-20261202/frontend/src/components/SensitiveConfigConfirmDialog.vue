<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(defineProps<{
  show: boolean;
  password: string;
  title?: string;
  summary: string;
  loading?: boolean;
}>(), {
  title: "敏感配置修改确认",
  loading: false,
});

const emit = defineEmits<{
  "update:show": [value: boolean];
  "update:password": [value: string];
  confirm: [];
}>();

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit("update:show", value),
});
const secret = computed({
  get: () => props.password,
  set: (value: string) => emit("update:password", value),
});

function cancel() {
  if (props.loading) return;
  secret.value = "";
  visible.value = false;
}

function confirm() {
  if (!secret.value || props.loading) return;
  emit("confirm");
}
</script>

<template>
  <van-popup
    v-model:show="visible"
    class="confirm-sheet"
    position="bottom"
    round
    safe-area-inset-bottom
    :close-on-click-overlay="!loading"
    @closed="secret = ''"
  >
    <header>
      <div>
        <span>二次验证</span>
        <h2>{{ title }}</h2>
      </div>
      <button type="button" :disabled="loading" aria-label="关闭" @click="cancel">×</button>
    </header>
    <p class="summary">{{ summary }}</p>
    <label>
      <span>配置修改密码</span>
      <input
        v-model="secret"
        type="password"
        maxlength="200"
        autocomplete="new-password"
        placeholder="输入 .env.local.docker 中配置的密码"
        autofocus
        @keyup.enter="confirm"
      />
    </label>
    <p class="hint">密码仅用于本次校验，不会保存在浏览器或数据库中。</p>
    <div class="actions">
      <van-button round block :disabled="loading" @click="cancel">取消</van-button>
      <van-button round block type="primary" :loading="loading" :disabled="!secret" @click="confirm">
        确认并全局生效
      </van-button>
    </div>
  </van-popup>
</template>

<style scoped>
.confirm-sheet{box-sizing:border-box;display:grid;gap:16px;width:min(100%,680px);padding:20px;margin:0 auto}.confirm-sheet header{display:flex;align-items:flex-start;justify-content:space-between}.confirm-sheet header span{color:var(--zy-color-brand);font-size:11px;font-weight:700}.confirm-sheet h2{margin:4px 0 0;font-size:19px}.confirm-sheet header button{border:0;background:transparent;color:var(--zy-color-muted);font-size:28px;line-height:24px}.summary{margin:0;padding:12px;border-radius:8px;background:var(--zy-color-brand-soft);color:var(--zy-color-brand);font-size:12px;line-height:19px}.confirm-sheet label{display:grid;gap:7px;font-size:13px;font-weight:600}.confirm-sheet input{width:100%;padding:12px;border:1px solid var(--zy-color-line);border-radius:9px;background:#fff;font:inherit}.hint{margin:0;color:var(--zy-color-muted);font-size:11px;line-height:18px}.actions{display:grid;grid-template-columns:1fr 1.4fr;gap:10px}
</style>
