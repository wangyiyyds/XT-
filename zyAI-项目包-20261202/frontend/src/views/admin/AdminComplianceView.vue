<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { KnowledgeBaseSummary } from "@/types/api";

const router = useRouter();
const items = ref<KnowledgeBaseSummary[]>([]);
const loading = ref(true);
const saving = ref(false);
const deletingId = ref<number | null>(null);
const name = ref("教育培训广告合规规则库");
const description = ref("教育培训广告红线、风险表述与禁用词清单");

async function load() {
  loading.value = true;
  try {
    const { data } = await api.get<{ items: KnowledgeBaseSummary[] }>("/knowledge-bases");
    items.value = data.items.filter(
      (item) => item.scope === "global" && item.category === "compliance",
    );
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "合规规则库加载失败") });
  } finally {
    loading.value = false;
  }
}

async function create() {
  if (!name.value.trim() || saving.value) return;
  saving.value = true;
  try {
    const { data } = await api.post<KnowledgeBaseSummary>("/knowledge-bases", {
      name: name.value.trim(),
      description: description.value.trim(),
      scope: "global",
      category: "compliance",
      is_default: true,
    });
    showToast("合规规则库已创建，请上传 PDF");
    await router.push(`/profile/knowledge-bases/${data.id}`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "创建失败") });
  } finally {
    saving.value = false;
  }
}

async function remove(item: KnowledgeBaseSummary) {
  try {
    await showConfirmDialog({
      title: "删除合规规则库",
      message: `删除“${item.name}”后，后续生成将不再调用其中的合规规则。`,
      confirmButtonText: "确认删除",
      confirmButtonColor: "var(--zy-color-danger)",
    });
  } catch {
    return;
  }
  deletingId.value = item.id;
  try {
    await api.delete(`/knowledge-bases/${item.id}`);
    items.value = items.value.filter((candidate) => candidate.id !== item.id);
    showToast("合规规则库已删除");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "删除失败") });
  } finally {
    deletingId.value = null;
  }
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="合规内容配置" />
  <main class="page page--detail compliance-page">
    <header><span>超级管理员</span><h1>广告合规规则</h1><p>上传红线、禁用词或行业规范 PDF。生成文案时会自动加载这些规则并在输出前完成合规自检。</p></header>
    <aside class="notice"><van-icon name="shield-o" /><span>合规规则独立于普通知识库，所有代理的后续文案生成都会自动调用，无需手工选择。</span></aside>
    <form class="surface panel" @submit.prevent="create">
      <label><span>规则库名称</span><input v-model="name" maxlength="100" /></label>
      <label><span>用途说明</span><textarea v-model="description" maxlength="500" rows="3" /></label>
      <van-button block round type="primary" native-type="submit" :loading="saving" :disabled="!name.trim()">创建规则库并上传 PDF</van-button>
    </form>
    <van-skeleton v-if="loading" :row="4" />
    <section v-else class="list">
      <article v-for="item in items" :key="item.id" class="surface">
        <button class="list-main" type="button" @click="router.push(`/profile/knowledge-bases/${item.id}`)">
          <strong>{{ item.name }}</strong>
          <span>{{ item.document_count }} 份规则文档 · {{ item.usable_fragment_count }} 个合规片段</span>
          <small>{{ item.is_selectable ? "生成时自动生效" : "请先上传 PDF 或规则文本" }}</small>
        </button>
        <button class="delete-button" type="button" :disabled="deletingId === item.id" :aria-label="`删除 ${item.name}`" @click="remove(item)">
          <van-loading v-if="deletingId === item.id" size="18" /><van-icon v-else name="delete-o" />
        </button>
      </article>
      <p v-if="!items.length">尚未配置合规规则库。</p>
    </section>
  </main>
</template>

<style scoped>
.compliance-page{display:grid;gap:16px;max-width:760px;margin:0 auto}.compliance-page header span{color:var(--zy-color-brand);font-size:11px;font-weight:700}.compliance-page h1{margin:4px 0;font-size:22px}.compliance-page p,.list small{margin:4px 0;color:var(--zy-color-muted);font-size:12px;line-height:19px}.notice{display:flex;gap:8px;padding:12px 14px;border-radius:8px;background:var(--zy-color-success-soft);color:var(--zy-color-success);font-size:11px;line-height:18px}.panel{display:grid;gap:12px;padding:16px}.panel label{display:grid;gap:6px;font-size:12px;font-weight:600}.panel input,.panel textarea{width:100%;padding:11px;border:1px solid var(--zy-color-line);border-radius:8px;background:#fff;font:inherit}.list{display:grid;gap:10px}.list article{display:grid;grid-template-columns:1fr 52px;overflow:hidden}.list-main{display:grid;gap:5px;padding:15px;border:0;background:#fff;text-align:left}.list-main span{color:var(--zy-color-brand);font-size:12px}.delete-button{display:grid;border:0;border-left:1px solid var(--zy-color-line);background:#fff;color:var(--zy-color-danger);font-size:18px;place-items:center}
</style>
