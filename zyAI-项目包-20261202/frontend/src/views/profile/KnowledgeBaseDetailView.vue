<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { showConfirmDialog, showToast } from "vant";

import { api, errorMessage } from "@/api/client";
import ZyEmptyState from "@/components/ZyEmptyState.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import type {
  KnowledgeBaseSummary,
  KnowledgeDocument,
  KnowledgeDocumentSummary,
} from "@/types/api";

const route = useRoute();
const knowledgeBaseId = Number(route.params.id);
const knowledgeBase = ref<KnowledgeBaseSummary | null>(null);
const documents = ref<KnowledgeDocumentSummary[]>([]);
const loading = ref(true);
const saving = ref(false);
const showEditor = ref(false);
const editingDocumentId = ref<number | null>(null);
const title = ref("");
const content = ref("");
const sourceType = ref<"text" | "text_file" | "markdown_file" | "pdf_file">("text");
const sourceLabel = ref("");

const editorTitle = computed(() => (editingDocumentId.value ? "编辑知识资料" : "添加知识资料"));
const canSave = computed(
  () => title.value.trim().length > 0 && content.value.trim().length >= 2 && !saving.value,
);

async function load() {
  loading.value = true;
  try {
    const [baseResponse, documentsResponse] = await Promise.all([
      api.get<KnowledgeBaseSummary>(`/knowledge-bases/${knowledgeBaseId}`),
      api.get<{ items: KnowledgeDocumentSummary[]; total: number }>(
        `/knowledge-bases/${knowledgeBaseId}/documents`,
      ),
    ]);
    knowledgeBase.value = baseResponse.data;
    documents.value = documentsResponse.data.items;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "知识库加载失败") });
  } finally {
    loading.value = false;
  }
}

function resetEditor() {
  editingDocumentId.value = null;
  title.value = "";
  content.value = "";
  sourceType.value = "text";
  sourceLabel.value = "";
}

function openCreate() {
  resetEditor();
  showEditor.value = true;
}

async function openEdit(item: KnowledgeDocumentSummary) {
  try {
    const response = await api.get<KnowledgeDocument>(
      `/knowledge-bases/${knowledgeBaseId}/documents/${item.id}`,
    );
    editingDocumentId.value = item.id;
    title.value = response.data.title;
    content.value = response.data.content;
    sourceType.value =
      response.data.source_type === "markdown_file"
        ? "markdown_file"
        : response.data.source_type === "text_file"
          ? "text_file"
          : "text";
    sourceLabel.value = response.data.source_label;
    showEditor.value = true;
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "资料读取失败") });
  }
}

async function saveDocument() {
  if (!canSave.value) return;
  saving.value = true;
  const payload = {
    title: title.value.trim(),
    content: content.value.trim(),
    source_type: sourceType.value,
    source_label: sourceLabel.value,
  };
  try {
    if (editingDocumentId.value) {
      await api.patch(
        `/knowledge-bases/${knowledgeBaseId}/documents/${editingDocumentId.value}`,
        {
          title: payload.title,
          content: payload.content,
          source_label: payload.source_label,
        },
      );
      showToast("知识资料已更新");
    } else {
      await api.post(`/knowledge-bases/${knowledgeBaseId}/documents`, payload);
      showToast("知识资料已加入检索");
    }
    showEditor.value = false;
    resetEditor();
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "资料保存失败") });
  } finally {
    saving.value = false;
  }
}

async function importFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  if (!/\.(txt|md|pdf)$/i.test(file.name)) {
    showToast("仅支持 PDF、TXT 和 Markdown 文件");
    return;
  }
  if (/\.pdf$/i.test(file.name)) {
    const form = new FormData();
    form.append("file", file);
    saving.value = true;
    try {
      await api.post(`/knowledge-bases/${knowledgeBaseId}/documents/upload`, form);
      showEditor.value = false;
      resetEditor();
      showToast("PDF 文字已解析并加入检索");
      await load();
    } catch (error) {
      showToast({ type: "fail", message: errorMessage(error, "PDF 解析或上传失败") });
    } finally {
      saving.value = false;
    }
    return;
  }
  try {
    const text = await file.text();
    if (!text.trim()) {
      showToast("文件中没有可导入的文字");
      return;
    }
    if (text.length > 100_000) {
      showToast("单份资料最多 10 万字，请拆分后导入");
      return;
    }
    title.value = file.name.replace(/\.(txt|md)$/i, "");
    content.value = text;
    sourceLabel.value = file.name;
    sourceType.value = file.name.toLowerCase().endsWith(".md")
      ? "markdown_file"
      : "text_file";
    showToast("文件已读取，请确认后保存");
  } catch {
    showToast({ type: "fail", message: "文件读取失败" });
  }
}

async function removeDocument(item: KnowledgeDocumentSummary) {
  try {
    await showConfirmDialog({
      title: "删除知识资料",
      message: `确定删除“${item.title}”及其检索片段吗？`,
      confirmButtonText: "确认删除",
    });
  } catch {
    return;
  }
  try {
    await api.delete(`/knowledge-bases/${knowledgeBaseId}/documents/${item.id}`);
    documents.value = documents.value.filter((candidate) => candidate.id !== item.id);
    showToast("知识资料已删除");
    await load();
  } catch (error) {
    showToast({ type: "fail", message: errorMessage(error, "删除失败") });
  }
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

onMounted(load);
</script>

<template>
  <ZyTopBar :title="knowledgeBase?.name || '知识库详情'" action-label="添加资料" @action="openCreate" />
  <main class="page page--detail detail-page">
    <van-skeleton v-if="loading" :row="7" />
    <template v-else>
      <section class="base-summary surface">
        <span><van-icon name="records-o" /></span>
        <div>
          <h1>{{ knowledgeBase?.name }}</h1>
          <p>{{ knowledgeBase?.description || "暂未填写用途说明" }}</p>
          <small>
            {{ knowledgeBase?.document_count ?? 0 }} 份资料 ·
            {{ knowledgeBase?.total_chars ?? 0 }} 字
          </small>
        </div>
      </section>

      <form v-if="showEditor" class="document-editor surface" @submit.prevent="saveDocument">
        <header>
          <div>
            <span>知识喂养</span>
            <h2>{{ editorTitle }}</h2>
          </div>
          <button
            type="button"
            aria-label="关闭资料编辑"
            @click="showEditor = false; resetEditor()"
          >
            <van-icon name="cross" />
          </button>
        </header>

        <label class="file-import">
          <input type="file" accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown" @change="importFile" />
          <van-icon name="upgrade" />
          <span>上传 PDF / TXT / Markdown</span>
        </label>
        <p class="format-note">PDF 会在服务端提取文字；扫描图片型 PDF 请先完成 OCR。单文件最大 10MB。</p>

        <label>
          <span>资料标题</span>
          <input v-model="title" maxlength="200" placeholder="例如：品牌定位与核心卖点" />
        </label>
        <label>
          <span>资料正文</span>
          <textarea
            v-model="content"
            rows="10"
            maxlength="100000"
            placeholder="粘贴真实、可复用的品牌、产品、行业或业务资料…"
          />
          <small>{{ content.length }} / 100000 字</small>
        </label>
        <div class="editor-actions">
          <van-button round plain native-type="button" @click="showEditor = false; resetEditor()">
            取消
          </van-button>
          <van-button
            type="primary"
            round
            native-type="submit"
            :disabled="!canSave"
            :loading="saving"
          >
            保存并加入检索
          </van-button>
        </div>
      </form>

      <section class="document-section">
        <header>
          <div>
            <h2>知识资料</h2>
            <p>保存后会自动拆成检索片段，生成时只取相关内容。</p>
          </div>
          <span>{{ documents.length }} 份</span>
        </header>

        <div v-if="documents.length" class="document-list">
          <article v-for="item in documents" :key="item.id" class="document-card surface">
            <button type="button" class="document-main" @click="openEdit(item)">
              <span class="file-icon">
                <van-icon :name="item.source_type === 'text' ? 'description-o' : 'notes-o'" />
              </span>
              <span>
                <strong>{{ item.title }}</strong>
                <small>
                  {{ item.char_count }} 字 · {{ item.chunk_count }} 个片段 ·
                  {{ formatTime(item.updated_at) }}
                </small>
                <i v-if="item.source_label">{{ item.source_label }}</i>
              </span>
              <van-icon name="edit" />
            </button>
            <button
              type="button"
              class="delete-button"
              :aria-label="`删除资料 ${item.title}`"
              @click="removeDocument(item)"
            >
              <van-icon name="delete-o" />
            </button>
          </article>
        </div>
        <div v-else class="surface empty-card">
          <ZyEmptyState
            title="还没有知识资料"
            description="粘贴文字，或从 TXT / Markdown 文件读取内容。"
            action-label="添加第一份资料"
            icon="description-o"
            @action="openCreate"
          />
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 760px;
  margin: 0 auto;
}

.base-summary {
  display: grid;
  grid-template-columns: 52px 1fr;
  gap: 13px;
  align-items: center;
  padding: 16px;
  background: linear-gradient(135deg, var(--zy-color-brand-soft), var(--zy-color-surface));
}

.base-summary > span {
  display: grid;
  width: 52px;
  height: 52px;
  border-radius: 17px;
  background: var(--zy-color-brand);
  color: #fff;
  font-size: 23px;
  place-items: center;
}

.base-summary h1 {
  margin: 0;
  color: var(--zy-color-ink);
  font-size: 19px;
}

.base-summary p {
  margin: 3px 0 0;
  color: var(--zy-color-muted);
  font-size: 12px;
  line-height: 18px;
}

.base-summary small {
  display: block;
  margin-top: 6px;
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 600;
}

.document-editor {
  display: grid;
  gap: 13px;
  padding: 16px;
  border-color: var(--zy-color-brand);
}

.document-editor header,
.document-section > header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.document-editor header span {
  color: var(--zy-color-brand);
  font-size: 11px;
  font-weight: 700;
}

.document-editor h2,
.document-section h2 {
  margin: 2px 0 0;
  color: var(--zy-color-ink);
  font-size: 16px;
}

.document-editor header button {
  display: grid;
  width: 44px;
  height: 44px;
  border: 0;
  background: transparent;
  color: var(--zy-color-muted);
  font-size: 18px;
  place-items: center;
}

.file-import {
  display: flex !important;
  gap: 8px;
  justify-content: center;
  align-items: center;
  min-height: 48px;
  border: 1px dashed var(--zy-color-brand);
  border-radius: var(--zy-radius-sm);
  background: var(--zy-color-brand-soft);
  color: var(--zy-color-brand);
  font-weight: 600;
  cursor: pointer;
}

.file-import input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
}

.format-note {
  margin: -7px 0 0;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.document-editor > label {
  display: grid;
  gap: 7px;
}

.document-editor > label > span {
  color: var(--zy-color-text);
  font-size: 12px;
  font-weight: 600;
}

.document-editor input:not([type="file"]),
.document-editor textarea {
  width: 100%;
  padding: 11px 12px;
  resize: vertical;
  border: 1px solid var(--zy-color-line);
  border-radius: var(--zy-radius-sm);
  outline: none;
  color: var(--zy-color-ink);
  line-height: 21px;
}

.document-editor textarea:focus,
.document-editor input:focus {
  border-color: var(--zy-color-brand);
}

.document-editor label small {
  color: var(--zy-color-muted);
  font-size: 10px;
  text-align: right;
}

.editor-actions {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}

.document-section {
  display: grid;
  gap: 12px;
}

.document-section header p {
  margin: 4px 0 0;
  color: var(--zy-color-muted);
  font-size: 11px;
  line-height: 17px;
}

.document-section > header > span {
  padding: 4px 9px;
  border-radius: 999px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-muted);
  font-size: 11px;
}

.document-list {
  display: grid;
  gap: 10px;
}

.document-card {
  display: grid;
  grid-template-columns: 1fr 48px;
  overflow: hidden;
}

.document-main {
  display: grid;
  grid-template-columns: 42px 1fr 20px;
  gap: 11px;
  align-items: center;
  min-height: 86px;
  padding: 13px;
  border: 0;
  background: transparent;
  color: inherit;
  text-align: left;
}

.file-icon {
  display: grid;
  width: 42px;
  height: 42px;
  border-radius: 13px;
  background: var(--zy-color-surface-2);
  color: var(--zy-color-brand);
  font-size: 19px;
  place-items: center;
}

.document-main > span:nth-child(2) {
  min-width: 0;
}

.document-main strong,
.document-main small,
.document-main i {
  display: block;
}

.document-main strong {
  overflow: hidden;
  color: var(--zy-color-ink);
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.document-main small,
.document-main i {
  margin-top: 4px;
  overflow: hidden;
  color: var(--zy-color-muted);
  font-size: 10px;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.document-main > .van-icon {
  color: var(--zy-color-placeholder);
}

.delete-button {
  display: grid;
  width: 48px;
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
</style>
