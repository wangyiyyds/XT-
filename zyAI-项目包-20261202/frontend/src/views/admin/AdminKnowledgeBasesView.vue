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
const name = ref("");
const description = ref("");
const category = ref<"enterprise" | "high_frequency_copy">("enterprise");
const isDefault = ref(true);

async function load() {
  loading.value = true;
  try {
    const { data } = await api.get<{ items: KnowledgeBaseSummary[] }>("/knowledge-bases");
    items.value = data.items.filter(
      (item) => item.scope === "global" && item.category !== "compliance",
    );
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "公共知识库加载失败") });
  } finally { loading.value = false; }
}

async function create() {
  if (!name.value.trim() || saving.value) return;
  saving.value = true;
  try {
    const { data } = await api.post<KnowledgeBaseSummary>("/knowledge-bases", {
      name: name.value.trim(), description: description.value.trim(), scope: "global",
      category: category.value, is_default: isDefault.value,
    });
    showToast("公共知识库已创建");
    await router.push(`/profile/knowledge-bases/${data.id}`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "创建失败") });
  } finally { saving.value = false; }
}

async function remove(item: KnowledgeBaseSummary) {
  try {
    await showConfirmDialog({
      title: "删除公共知识库",
      message: `“${item.name}”中的资料和检索片段会一并删除，确定继续吗？`,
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
    showToast("公共知识库已删除");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "删除失败") });
  } finally {
    deletingId.value = null;
  }
}
onMounted(load);
</script>

<template>
  <ZyTopBar title="知识库管理" />
  <main class="page page--detail admin-page">
    <header><span>超级管理员</span><h1>公共知识库</h1><p>维护企业知识与高频文案资料，默认知识库由所有代理继承。</p></header>
    <form class="surface panel" @submit.prevent="create">
      <label><span>知识库名称</span><input v-model="name" maxlength="100" placeholder="例如：企业产品与品牌资料" /></label>
      <label><span>知识库类型</span><select v-model="category"><option value="enterprise">企业知识库</option><option value="high_frequency_copy">高频文案知识库</option></select></label>
      <label><span>用途说明</span><textarea v-model="description" maxlength="500" rows="3" /></label>
      <van-checkbox v-model="isDefault">所有代理默认使用</van-checkbox>
      <van-button block round type="primary" native-type="submit" :loading="saving" :disabled="!name.trim()">创建并上传资料</van-button>
    </form>
    <van-skeleton v-if="loading" :row="5" />
    <section v-else class="list">
      <article v-for="item in items" :key="item.id" class="surface list-item">
        <button type="button" class="list-main" @click="router.push(`/profile/knowledge-bases/${item.id}`)">
          <strong>{{ item.name }}</strong><span>{{ item.category === "enterprise" ? "企业知识库" : "高频文案知识库" }} · {{ item.is_default ? "默认继承" : "按需使用" }}</span>
          <small>{{ item.document_count }} 份资料 · {{ item.usable_fragment_count }} 个片段</small>
        </button>
        <button type="button" class="delete-button" :disabled="deletingId === item.id" :aria-label="`删除 ${item.name}`" @click="remove(item)">
          <van-loading v-if="deletingId === item.id" size="18" />
          <van-icon v-else name="delete-o" />
        </button>
      </article>
      <p v-if="!items.length">尚未创建公共知识库。</p>
    </section>
  </main>
</template>

<style scoped>
.admin-page{display:grid;gap:16px;max-width:760px;margin:0 auto}.admin-page header span{color:var(--zy-color-brand);font-size:11px;font-weight:700}.admin-page h1{margin:4px 0;font-size:22px}.admin-page p,.list small{color:var(--zy-color-muted);font-size:12px;line-height:19px}.panel{display:grid;gap:12px;padding:16px}.panel label{display:grid;gap:6px;font-size:12px;font-weight:600}.panel input,.panel textarea,.panel select{width:100%;padding:11px;border:1px solid var(--zy-color-line);border-radius:8px;background:#fff;font:inherit}.list{display:grid;gap:10px}.list-item{display:grid;grid-template-columns:1fr 52px;overflow:hidden}.list-main{display:grid;gap:5px;padding:15px;text-align:left;border:0;background:#fff}.list span{color:var(--zy-color-brand);font-size:12px}.delete-button{display:grid;border:0;border-left:1px solid var(--zy-color-line);background:#fff;color:var(--zy-color-danger);font-size:18px;place-items:center}.delete-button:disabled{opacity:.55}
</style>
