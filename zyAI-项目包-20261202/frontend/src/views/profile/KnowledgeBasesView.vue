<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type { KnowledgeBaseSummary } from "@/types/api";

const router = useRouter();
const items = ref<KnowledgeBaseSummary[]>([]);
const loading = ref(true);
const creating = ref(false);
const showCreate = ref(false);
const name = ref("");
const description = ref("");

async function load() {
  loading.value = true;
  try {
    const response = await api.get<{ items: KnowledgeBaseSummary[]; total: number }>(
      "/knowledge-bases",
    );
    items.value = response.data.items.filter((item) => item.category !== "compliance");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "知识库加载失败") });
  } finally {
    loading.value = false;
  }
}

async function createKnowledgeBase() {
  if (!name.value.trim() || creating.value) return;
  creating.value = true;
  try {
    const response = await api.post<KnowledgeBaseSummary>("/knowledge-bases", {
      name: name.value.trim(),
      description: description.value.trim(),
    });
    showToast("知识库已创建");
    showCreate.value = false;
    name.value = "";
    description.value = "";
    await router.push(`/profile/knowledge-bases/${response.data.id}`);
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "知识库创建失败") });
  } finally {
    creating.value = false;
  }
}

async function removeKnowledgeBase(item: KnowledgeBaseSummary) {
  if (item.inherited) return;
  try {
    await showConfirmDialog({
      title: "删除知识库",
      message: `“${item.name}”中的资料和检索片段会一并删除，已有选题不会自动改写。`,
      confirmButtonText: "确认删除",
    });
  } catch {
    return;
  }
  try {
    await api.delete(`/knowledge-bases/${item.id}`);
    items.value = items.value.filter((candidate) => candidate.id !== item.id);
    showToast("知识库已删除");
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "删除失败") });
  }
}

function formatChars(value: number) {
  if (value < 1000) return `${value} 字`;
  return `${(value / 1000).toFixed(value >= 10_000 ? 0 : 1)}k 字`;
}

function availabilityText(item: KnowledgeBaseSummary) {
  if (item.availability_status === "ready") return "可用于生成";
  if (item.availability_status === "partially_ready") return "部分资料可用";
  if (item.availability_status === "processing") return "资料处理中";
  if (item.availability_status === "failed") return "处理失败";
  return "空库";
}

onMounted(load);
</script>

<template>
  <ZyTopBar title="我的知识库" />
  <main class="page page--detail knowledge-page">
    <header class="knowledge-header">
      <div>
        <span>代理专属</span>
        <h1>给 AI 可复用的真实资料</h1>
        <p>每个代理只能查看和使用自己的知识库。创建选题时可以多选。</p>
      </div>
      <van-button type="primary" round icon="plus" @click="showCreate = !showCreate">
        新建
      </van-button>
    </header>

    <aside class="safety-note">
      <van-icon name="shield-o" />
      <p>仅当前代理账号可见；其他代理不能查看、选择或调用这些资料。</p>
    </aside>

    <form v-if="showCreate" class="create-card surface" @submit.prevent="createKnowledgeBase">
      <label>
        <span>知识库名称</span>
        <input
          v-model="name"
          maxlength="100"
          placeholder="例如：品牌资料库"
          autocomplete="off"
        />
      </label>
      <label>
        <span>用途说明（可选）</span>
        <textarea
          v-model="description"
          rows="3"
          maxlength="500"
          placeholder="这批资料适合生成哪些内容"
        />
      </label>
      <div>
        <van-button round plain native-type="button" @click="showCreate = false">取消</van-button>
        <van-button
          type="primary"
          round
          native-type="submit"
          :loading="creating"
          :disabled="!name.trim()"
        >
          创建并添加资料
        </van-button>
      </div>
    </form>

    <van-skeleton v-if="loading" :row="6" />
    <section v-else-if="items.length" class="knowledge-list">
      <article v-for="item in items" :key="item.id" class="knowledge-card surface">
        <button
          type="button"
          class="knowledge-card__main"
          @click="item.inherited ? undefined : router.push(`/profile/knowledge-bases/${item.id}`)"
        >
          <span class="knowledge-icon"><van-icon name="records-o" /></span>
          <span>
            <strong>{{ item.name }}</strong>
            <small v-if="item.inherited">管理员公共知识库 · 自动继承</small>
            <small>{{ item.description || "暂未填写用途说明" }}</small>
            <i>
              {{ availabilityText(item) }} · {{ item.ready_document_count }} /
              {{ item.document_count }} 份可用 · {{ formatChars(item.total_chars) }}
            </i>
          </span>
          <van-icon name="arrow" />
        </button>
        <button v-if="!item.inherited"
          type="button"
          class="delete-button"
          :aria-label="`删除知识库 ${item.name}`"
          @click="removeKnowledgeBase(item)"
        >
          <van-icon name="delete-o" />
        </button>
      </article>
    </section>
    <section v-else class="surface empty-card">
      <ZyEmptyState
        title="还没有知识库"
        description="先创建一个资料库，再粘贴品牌、产品或行业知识。"
        action-label="创建第一个知识库"
        icon="records-o"
        @action="showCreate = true"
      />
    </section>

  </main>
</template>

<style scoped>
.knowledge-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 760px;
  margin: 0 auto;
}

.knowledge-header {
  display: flex;
  gap: 16px;
  justify-content: space-between;
  align-items: flex-start;
}

.knowledge-header > div {
  min-width: 0;
}

.knowledge-header span {
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 700;
}

.knowledge-header h1 {
  margin: 3px 0 0;
  color: var(--zy-color-ink);
  font-size: 22px;
  line-height: 30px;
}

.knowledge-header p {
  margin: 6px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 19px;
}

.create-card {
  display: grid;
  gap: 14px;
  padding: 16px;
  border-color: var(--zy-color-brand);
}

.create-card label {
  display: grid;
  gap: 7px;
}

.create-card label > span {
  color: var(--zy-color-text);
  font-size: 12px;
  font-weight: 600;
}

.create-card input,
.create-card textarea {
  width: 100%;
  padding: 11px 12px;
  resize: vertical;
  border: 1px solid var(--zy-color-line);
  border-radius: var(--zy-radius-sm);
  outline: none;
  background: var(--zy-color-surface);
  color: var(--zy-color-ink);
  line-height: 21px;
}

.create-card input:focus,
.create-card textarea:focus {
  border-color: var(--zy-color-brand);
}

.create-card > div {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}

.knowledge-list {
  display: grid;
  gap: 10px;
}

.knowledge-card {
  display: grid;
  grid-template-columns: 1fr 48px;
  overflow: hidden;
}

.knowledge-card__main {
  display: grid;
  grid-template-columns: 44px 1fr 20px;
  gap: 11px;
  align-items: center;
  min-height: 94px;
  padding: 14px;
  border: 0;
  background: transparent;
  color: inherit;
  text-align: left;
}

.knowledge-icon {
  display: grid;
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-size: 20px;
  place-items: center;
}

.knowledge-card__main > span:nth-child(2) {
  min-width: 0;
}

.knowledge-card strong,
.knowledge-card small,
.knowledge-card i {
  display: block;
}

.knowledge-card strong {
  color: var(--zy-color-ink);
  font-size: 15px;
}

.knowledge-card small {
  margin-top: 3px;
  overflow: hidden;
  color: var(--zy-color-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.knowledge-card i {
  margin-top: 5px;
  color: var(--zy-color-brand);
  font-size: 11px;
  font-style: normal;
}

.knowledge-card__main > .van-icon {
  color: var(--zy-color-placeholder);
}

.delete-button {
  display: grid;
  width: 48px;
  min-height: 48px;
  border: 0;
  border-left: 1px solid var(--zy-color-line);
  background: transparent;
  color: var(--zy-color-muted);
  font-size: 18px;
  place-items: center;
}

.empty-card {
  overflow: hidden;
}

.safety-note {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  padding: 12px 14px;
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
}

.safety-note p {
  margin: 0;
  font-size: 11px;
  line-height: 18px;
}
</style>
