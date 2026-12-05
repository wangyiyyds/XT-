<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { showToast } from "vant";

import { createDailyContentTask, queueDailyContentTask } from "@/api/contentMarketing";
import { errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import { useContentMarketingStore } from "@/stores/contentMarketing";
import { useAuthStore } from "@/stores/auth";
import {
  clearIdempotencyIntent,
  getIdempotencyIntent,
  IdempotencyStorageError,
} from "@/utils/idempotencyIntent";

const router = useRouter();
const contentMarketing = useContentMarketingStore();
const auth = useAuthStore();
const taskDate = ref(new Intl.DateTimeFormat("sv-SE").format(new Date()));
const brief = ref("");
const playbookVersionId = ref<number>();
const identityVersionIds = ref<number[]>([]);
const knowledgeBaseIds = ref<number[]>([]);
const submitting = ref(false);
const queueing = ref(false);

const selectablePlaybooks = computed(() =>
  (contentMarketing.playbooks.data ?? []).filter((item) => item.status === "active"),
);
const selectableIdentities = computed(() =>
  (contentMarketing.identities.data ?? []).filter((item) => item.status === "active"),
);
const selectableKnowledgeBases = computed(() =>
  (contentMarketing.knowledgeBases.data ?? []).filter((item) => item.is_selectable),
);
const canCreate = computed(
  () =>
    Boolean(taskDate.value && brief.value.trim() && playbookVersionId.value) &&
    identityVersionIds.value.length > 0 &&
    Boolean(auth.user?.id) &&
    !submitting.value,
);

async function createTask() {
  if (!canCreate.value || !playbookVersionId.value || !auth.user) return;
  const accountId = auth.user.id;
  submitting.value = true;
  try {
    const knowledge_selections = knowledgeBaseIds.value.map((knowledge_base_id) => {
      const item = selectableKnowledgeBases.value.find((base) => base.id === knowledge_base_id);
      if (!item) throw new Error("知识库状态已变化，请重新选择");
      return { knowledge_base_id, revision: item.revision };
    });
    const input = {
        task_date: taskDate.value,
        brief: brief.value.trim(),
        playbook_version_id: playbookVersionId.value,
        matrix_identity_version_ids: identityVersionIds.value,
        knowledge_selections,
      };
    const intent = getIdempotencyIntent(accountId, "create", JSON.stringify(input));
    const data = await createDailyContentTask(input, intent.key);
    if (auth.user?.id !== accountId) return;
    clearIdempotencyIntent(accountId, "create", intent);
    contentMarketing.acceptTask(data);
    showToast("任务草稿已创建");
  } catch (error) {
    if (auth.user?.id !== accountId) return;
    showToast({
      type: "fail",
      message: error instanceof IdempotencyStorageError ? error.message : errorMessage(error, "任务创建失败"),
    });
  } finally {
    submitting.value = false;
  }
}

async function queueTask() {
  const current = contentMarketing.task.data;
  if (!current || current.status !== "draft" || queueing.value || !auth.user) return;
  const accountId = auth.user.id;
  queueing.value = true;
  try {
    const fingerprint = `${current.id}:${current.status}`;
    const intent = getIdempotencyIntent(accountId, "queue", fingerprint);
    const data = await queueDailyContentTask(current.id, intent.key);
    if (auth.user?.id !== accountId) return;
    clearIdempotencyIntent(accountId, "queue", intent);
    contentMarketing.acceptTask(data);
    showToast("任务已进入队列");
  } catch (error) {
    if (auth.user?.id !== accountId) return;
    showToast({
      type: "fail",
      message: error instanceof IdempotencyStorageError ? error.message : errorMessage(error, "任务排队失败"),
    });
  } finally {
    queueing.value = false;
  }
}

onMounted(contentMarketing.loadDefinitions);
</script>

<template>
  <ZyTopBar title="创建矩阵日更任务" />
  <main class="page page--detail matrix-page">
    <header class="page-intro">
      <span>内容 · 矩阵日更</span>
      <h1>创建真实任务草稿</h1>
      <p>规则、身份和知识库版本均来自当前账号；提交后由服务端冻结快照。</p>
    </header>

    <CapabilityNotice
      v-if="contentMarketing.playbooks.status === 'forbidden' || contentMarketing.identities.status === 'forbidden'"
      tone="danger"
      title="无权读取任务配置"
      description="当前账号不能读取规则或矩阵身份，请重新登录或联系管理员。"
      action-label="重试"
      @action="contentMarketing.loadDefinitions"
    />
    <CapabilityNotice
      v-else-if="contentMarketing.playbooks.status === 'failed' || contentMarketing.identities.status === 'failed' || contentMarketing.knowledgeBases.status === 'failed'"
      tone="warning"
      title="配置读取失败"
      description="已保留最近一次成功读取的配置；请检查网络后重试。"
      action-label="重试"
      @action="contentMarketing.loadDefinitions"
    />

    <van-skeleton
      v-if="contentMarketing.playbooks.status === 'loading' && !contentMarketing.playbooks.data"
      :row="6"
      class="surface form-loading"
    />
    <van-form v-else class="task-form surface" @submit="createTask">
      <van-field v-model="taskDate" type="date" label="任务日期" required />
      <van-field
        v-model="brief"
        type="textarea"
        label="创作要求"
        placeholder="填写本次矩阵日更的真实创作要求"
        maxlength="10000"
        autosize
        show-word-limit
        required
      />

      <fieldset>
        <legend>规则模板（不可变版本）</legend>
        <van-radio-group v-model="playbookVersionId">
          <van-cell-group inset>
            <van-cell
              v-for="item in selectablePlaybooks"
              :key="item.latest_version.id"
              clickable
              :title="item.name"
              :label="`规则版本 v${item.latest_version.version}`"
              @click="playbookVersionId = item.latest_version.id"
            >
              <template #right-icon><van-radio :name="item.latest_version.id" /></template>
            </van-cell>
          </van-cell-group>
        </van-radio-group>
        <p v-if="!selectablePlaybooks.length" class="empty-copy">当前没有可用规则模板。</p>
      </fieldset>

      <fieldset>
        <legend>矩阵内容身份（版本快照）</legend>
        <van-checkbox-group v-model="identityVersionIds">
          <van-cell-group inset>
            <van-cell
              v-for="item in selectableIdentities"
              :key="item.latest_version.id"
              clickable
              :title="item.name"
              :label="`身份版本 v${item.latest_version.version} · ${item.latest_version.platform}`"
              @click="identityVersionIds.includes(item.latest_version.id) ? identityVersionIds = identityVersionIds.filter((id) => id !== item.latest_version.id) : identityVersionIds.push(item.latest_version.id)"
            >
              <template #right-icon><van-checkbox :name="item.latest_version.id" /></template>
            </van-cell>
          </van-cell-group>
        </van-checkbox-group>
        <p v-if="!selectableIdentities.length" class="empty-copy">当前没有可用矩阵身份。</p>
      </fieldset>

      <fieldset>
        <legend>知识库 revision（公共默认＋私有可选）</legend>
        <p class="field-help">管理员标记为默认的公共知识库会自动参与检索；这里可追加私有或非默认知识库。选择范围不代表已经实际引用。</p>
        <van-checkbox-group v-model="knowledgeBaseIds">
          <van-cell-group inset>
            <van-cell
              v-for="item in selectableKnowledgeBases"
              :key="item.id"
              clickable
              :title="item.name"
              :label="`revision ${item.revision} · 可用片段 ${item.usable_fragment_count}`"
              @click="knowledgeBaseIds.includes(item.id) ? knowledgeBaseIds = knowledgeBaseIds.filter((id) => id !== item.id) : knowledgeBaseIds.push(item.id)"
            >
              <template #right-icon><van-checkbox :name="item.id" /></template>
            </van-cell>
          </van-cell-group>
        </van-checkbox-group>
        <p v-if="!selectableKnowledgeBases.length" class="empty-copy">暂无可选择知识库，可创建无知识库任务。</p>
      </fieldset>

      <div class="form-action">
        <van-button block round type="primary" native-type="submit" :loading="submitting" :disabled="!canCreate">
          创建任务草稿
        </van-button>
      </div>
    </van-form>

    <section v-if="contentMarketing.task.data" class="created-task surface" aria-live="polite">
      <div><span>任务 #{{ contentMarketing.task.data.id }}</span><strong>{{ contentMarketing.task.data.status }}</strong></div>
      <p>{{ contentMarketing.task.data.brief }}</p>
      <small>实际引用尚未产生；选择快照不计作引用。</small>
      <div class="task-actions">
        <van-button
          v-if="contentMarketing.task.data.status === 'draft'"
          type="primary"
          round
          :loading="queueing"
          @click="queueTask"
        >进入队列</van-button>
        <van-button round @click="router.push(`/content/matrix-daily/tasks/${contentMarketing.task.data.id}`)">查看任务</van-button>
      </div>
    </section>

    <CapabilityNotice tone="warning" title="结果能力仍受门禁保护" :description="contentMarketing.resultGate.reason" />
  </main>
</template>

<style scoped>
.matrix-page { display: grid; gap: 16px; width: 100%; max-width: 760px; margin: 0 auto; }
.page-intro > span { color: var(--zy-color-brand); font-size: 11px; font-weight: 700; }
.page-intro h1 { margin: 4px 0 0; color: var(--zy-color-ink); font-size: 22px; line-height: 30px; }
.page-intro p, .field-help, .empty-copy { margin: 5px 0 0; color: var(--zy-color-muted); font-size: 12px; line-height: 19px; }
.form-loading, .task-form, .created-task { padding: 14px; }
.task-form { display: grid; gap: 16px; min-width: 0; }
fieldset { min-width: 0; margin: 0; padding: 0; border: 0; }
legend { margin-bottom: 8px; color: var(--zy-color-ink); font-weight: 650; }
.van-cell-group--inset { margin: 0; border: 1px solid var(--zy-color-line); }
.van-cell { min-height: 58px; }
.task-form :deep(.van-cell__title) { min-width: 0; overflow-wrap: anywhere; }
.form-action { padding-top: 2px; }
.created-task > div:first-child { display: flex; justify-content: space-between; gap: 12px; }
.created-task span, .created-task strong { color: var(--zy-color-brand); }
.created-task p { overflow-wrap: anywhere; }
.created-task small { color: var(--zy-color-muted); }
.task-actions { display: flex; gap: 10px; margin-top: 14px; }
@media (max-width: 389px) { .task-actions { flex-direction: column; } }
</style>
