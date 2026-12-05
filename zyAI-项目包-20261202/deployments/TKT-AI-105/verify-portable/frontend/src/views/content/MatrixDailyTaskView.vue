<script setup lang="ts">
import axios from "axios";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { showToast } from "vant";

import {
  confirmDailyContentPackage,
  createDailyContentScriptDraftHandoff,
  executeDailyContentRevision,
  getDailyContentPackage,
  listDailyContentPackages,
  preflightDailyContentRevision,
  queueDailyContentTask,
  retryDailyContentTask,
} from "@/api/contentMarketing";
import { errorMessage } from "@/api/client";
import CapabilityNotice from "@/components/CapabilityNotice.vue";
import ZyTopBar from "@/components/ZyTopBar.vue";
import { useContentMarketingStore } from "@/stores/contentMarketing";
import { useAuthStore } from "@/stores/auth";
import type {
  AsyncResource,
  ContentRevisionType,
  MarketingContentPackageDetail,
  MarketingContentPackageList,
  MarketingContentRevisionPreflightResponse,
  PackageConfirmationFailureStatus,
  RevisionExecutionFailureStatus,
  ScriptDraftHandoffFailureStatus,
  MarketingContentScriptDraftHandoffResponse,
} from "@/types/contentMarketing";
import {
  canConfirmMarketingContentPackage,
  packageConfirmationFailureStatus,
  revisionExecutionFailureStatus,
  revisionPreflightFailureStatus,
  RevisionExecutionContractError,
  RevisionPreflightContractError,
  scriptDraftHandoffFailureStatus,
  ScriptDraftHandoffContractError,
  validateRevisionExecutionDetail,
} from "@/types/contentMarketing";
import {
  clearIdempotencyIntent,
  getIdempotencyIntent,
  IdempotencyStorageError,
} from "@/utils/idempotencyIntent";
import {
  buildPackageVersionTrees,
  createPackageRequestGate,
  packageFailureStatus,
  PackageContractError,
} from "@/utils/packageRead";

const route = useRoute();
const router = useRouter();
const store = useContentMarketingStore();
const auth = useAuthStore();
const taskId = computed(() => Number(route.params.id));
const acting = ref(false);
const packages = ref<AsyncResource<MarketingContentPackageList>>({ status: "idle", data: null, error: null });
const packageDetail = ref<AsyncResource<MarketingContentPackageDetail>>({ status: "idle", data: null, error: null });
const packageConfirmation = ref<{
  status: "idle" | "loading" | PackageConfirmationFailureStatus;
  error: string | null;
}>({ status: "idle", error: null });
const confirmingPackageId = ref<number | null>(null);
type RevisionPreflightStatus = "idle" | "loading" | "passed" | "forbidden" | "not_found" | "conflict" | "invalid" | "weak" | "failed";
const revisionPreflight = ref<{
  status: RevisionPreflightStatus;
  data: MarketingContentRevisionPreflightResponse | null;
  error: string | null;
}>({ status: "idle", data: null, error: null });
const revisionType = ref<ContentRevisionType>("condense");
const revisionInstruction = ref("");
type RevisionExecutionStatus = "idle" | "loading" | "syncing" | "succeeded" | "sync_failed" | RevisionExecutionFailureStatus;
const revisionExecution = ref<{
  status: RevisionExecutionStatus;
  data: MarketingContentPackageDetail | null;
  error: string | null;
}>({ status: "idle", data: null, error: null });
const executingRevisionIntentKey = ref<string | null>(null);
type ScriptHandoffStatus = "idle" | "loading" | "draft_ready" | "confirmed_ready" | ScriptDraftHandoffFailureStatus;
const scriptHandoff = ref<{
  status: ScriptHandoffStatus;
  data: MarketingContentScriptDraftHandoffResponse | null;
  error: string | null;
}>({ status: "idle", data: null, error: null });
const scriptHandoffIntentKey = ref<string | null>(null);
const selectedPackageId = ref<number | null>(null);
const selectedIdentityVersionId = ref<number | null>(null);
const listGate = createPackageRequestGate();
const detailGate = createPackageRequestGate();
const revisionGate = createPackageRequestGate();
const revisionExecutionGate = createPackageRequestGate();
const scriptHandoffGate = createPackageRequestGate();
const task = computed(() => store.task.data?.id === taskId.value ? store.task.data : null);
const canRetry = computed(() => task.value?.status === "failed" || task.value?.status === "partial");
const packageVersionTrees = computed(() => packages.value.data
  ? buildPackageVersionTrees(packages.value.data.items)
  : []);
const selectedPackageVersionTree = computed(() => packageVersionTrees.value.find(
  (tree) => tree.matrix_identity_version_id === selectedIdentityVersionId.value,
) ?? null);
const packageTreeWeak = computed(() => packages.value.status === "failed" && packages.value.data !== null);
const revisionExecutionUnknown = computed(() => ["loading", "syncing", "weak", "failed", "sync_failed"].includes(
  revisionExecution.value.status,
));
const detailContent = computed(() => packageDetail.value.data
  ? JSON.stringify(packageDetail.value.data.content_json, null, 2)
  : "");
const selectedTarget = computed(() => task.value?.targets.find(
  (target) => target.id === packageDetail.value.data?.target_id,
));
const canConfirmPackage = computed(() => {
  if (!task.value || !packageDetail.value.data || store.task.status === "failed") return false;
  return canConfirmMarketingContentPackage(
    task.value.status,
    selectedTarget.value?.status,
    packageDetail.value.data.status,
    packageDetail.value.data.confirmed_at,
  );
});
const canPreflightRevision = computed(() => Boolean(
  task.value
  && packageDetail.value.data
  && ["partial", "succeeded"].includes(task.value.status)
  && selectedTarget.value?.status === "succeeded"
  && packageDetail.value.data.status === "confirmed"
  && packageDetail.value.data.confirmed_at
));
const canHandoffScript = computed(() => {
  const detail = packageDetail.value.data;
  return Boolean(
    task.value
    && detail
    && store.task.status !== "failed"
    && typeof task.value.topic_id === "number"
    && Number.isInteger(task.value.topic_id)
    && task.value.topic_id > 0
    && ["partial", "succeeded"].includes(task.value.status)
    && selectedTarget.value?.status === "succeeded"
    && detail.status === "confirmed"
    && detail.confirmed_at
    && !["not_found", "conflict", "invalid"].includes(scriptHandoff.value.status)
  );
});
const canExecuteRevision = computed(() => {
  const detail = packageDetail.value.data;
  const preflight = revisionPreflight.value.data;
  const instruction = revisionInstruction.value.trim();
  return Boolean(
    canPreflightRevision.value
    && revisionPreflight.value.status === "passed"
    && detail
    && preflight
    && preflight.parent_package_id === detail.id
    && preflight.revision_type === revisionType.value
    && preflight.instruction === instruction
    && !["not_found", "conflict", "invalid"].includes(revisionExecution.value.status)
  );
});

function resetRevisionExecution() {
  revisionExecutionGate.reset();
  executingRevisionIntentKey.value = null;
  revisionExecution.value = { status: "idle", data: null, error: null };
}

function resetScriptHandoff() {
  scriptHandoffGate.reset();
  scriptHandoffIntentKey.value = null;
  scriptHandoff.value = { status: "idle", data: null, error: null };
}

function scriptHandoffIntentAction(currentTaskId: number, packageId: number) {
  return `package-script-draft:${currentTaskId}:${packageId}`;
}

function scriptHandoffIntentFingerprint(
  currentTaskId: number,
  detail: MarketingContentPackageDetail,
  topicId: number,
) {
  return JSON.stringify([
    currentTaskId,
    detail.id,
    detail.version,
    topicId,
    detail.matrix_identity_version_id,
  ]);
}

function scriptHandoffRoute(response: MarketingContentScriptDraftHandoffResponse) {
  return response.handoff_state === "script_draft_ready"
    ? `/content/scripts/${response.script_id}/edit`
    : `/content/scripts/${response.script_id}/video`;
}

function scriptHandoffStillCurrent(
  token: { revision: number; accountId: number; taskId: number },
  accountId: number,
  currentTaskId: number,
  packageId: number,
  fingerprint: string,
) {
  const detail = packageDetail.value.data;
  const topicId = task.value?.topic_id;
  return Boolean(
    auth.user
    && task.value
    && typeof topicId === "number"
    && Number.isInteger(topicId)
    && topicId > 0
    && scriptHandoffGate.accepts(token, auth.user.id, taskId.value)
    && auth.user.id === accountId
    && taskId.value === currentTaskId
    && task.value.id === currentTaskId
    && selectedPackageId.value === packageId
    && detail?.id === packageId
    && scriptHandoffIntentFingerprint(currentTaskId, detail, topicId) === fingerprint
  );
}

function revisionIntentAction(currentTaskId: number, packageId: number) {
  return `package-revision:${currentTaskId}:${packageId}`;
}

function revisionIntentFingerprint(
  currentTaskId: number,
  detail: MarketingContentPackageDetail,
  revision: ContentRevisionType,
  instruction: string,
) {
  return JSON.stringify([currentTaskId, detail.id, detail.version, revision, instruction]);
}

function revisionExecutionStillCurrent(
  token: { revision: number; accountId: number; taskId: number },
  accountId: number,
  currentTaskId: number,
  packageId: number,
  fingerprint: string,
) {
  const detail = packageDetail.value.data;
  return Boolean(
    auth.user
    && revisionExecutionGate.accepts(token, auth.user.id, taskId.value)
    && auth.user.id === accountId
    && taskId.value === currentTaskId
    && selectedPackageId.value === packageId
    && detail?.id === packageId
    && revisionIntentFingerprint(
      currentTaskId,
      detail,
      revisionType.value,
      revisionInstruction.value.trim(),
    ) === fingerprint
  );
}

function changeRevisionIntent() {
  if (revisionExecution.value.status !== "idle") resetRevisionExecution();
}

function resetRevisionPreflight(clearInput = true) {
  revisionGate.reset();
  revisionPreflight.value = { status: "idle", data: null, error: null };
  if (clearInput) {
    revisionType.value = "condense";
    revisionInstruction.value = "";
  }
}

function resetPackageConfirmation() {
  packageConfirmation.value = { status: "idle", error: null };
  confirmingPackageId.value = null;
}

function clearPackageVersionSelection(clearIdentity = true) {
  detailGate.reset();
  resetRevisionPreflight();
  resetPackageConfirmation();
  selectedPackageId.value = null;
  packageDetail.value = { status: "idle", data: null, error: null };
  if (clearIdentity) selectedIdentityVersionId.value = null;
}

function acceptPackageList(data: MarketingContentPackageList) {
  const trees = buildPackageVersionTrees(data.items);
  if (!trees.length) {
    clearPackageVersionSelection();
    packages.value = { status: "empty", data, error: null };
    return;
  }
  const identityId = trees.some(
    (tree) => tree.matrix_identity_version_id === selectedIdentityVersionId.value,
  )
    ? selectedIdentityVersionId.value as number
    : trees[0].matrix_identity_version_id;
  const selectedPackage = data.items.find((item) => item.id === selectedPackageId.value);
  if (selectedPackageId.value !== null && selectedPackage?.matrix_identity_version_id !== identityId) {
    clearPackageVersionSelection(false);
  }
  selectedIdentityVersionId.value = identityId;
  packages.value = { status: "ready", data, error: null };
}

function selectPackageIdentity(event: Event) {
  if (packages.value.status !== "ready" || packageTreeWeak.value || store.task.status === "failed") return;
  const identityId = Number((event.target as HTMLSelectElement).value);
  if (
    identityId === selectedIdentityVersionId.value
    || !packageVersionTrees.value.some((tree) => tree.matrix_identity_version_id === identityId)
  ) return;
  selectedIdentityVersionId.value = identityId;
  clearPackageVersionSelection(false);
}

function packageFailure<T>(error: unknown, fallback: string): AsyncResource<T> {
  const message = error instanceof PackageContractError
    ? "服务端返回的内容包结构不完整，已停止显示。"
    : errorMessage(error, fallback);
  if (axios.isAxiosError(error) && packageFailureStatus(error.response?.status) === "forbidden") {
    return { status: "forbidden", data: null, error: message };
  }
  return { status: "failed", data: null, error: message };
}

async function loadPackages() {
  if (!auth.user) return;
  const currentTaskId = taskId.value;
  const accountId = auth.user.id;
  const token = listGate.begin(accountId, currentTaskId);
  const previous = packages.value.data;
  packages.value = { status: "loading", data: previous, error: null };
  try {
    const data = await listDailyContentPackages(currentTaskId);
    if (!auth.user || !listGate.accepts(token, auth.user.id, taskId.value)) return;
    acceptPackageList(data);
  } catch (error) {
    if (!auth.user || !listGate.accepts(token, auth.user.id, taskId.value)) return;
    if (axios.isAxiosError(error) && !error.response && previous) {
      packages.value = {
        status: "failed",
        data: previous,
        error: "网络不稳定，已保留最近一次账号版本树，可恢复后重试。",
      };
      return;
    }
    clearPackageVersionSelection();
    packages.value = packageFailure(error, "内容包加载失败");
  }
}

async function loadPackageDetail(packageId: number) {
  if (!auth.user) return;
  if (selectedPackageId.value !== packageId) {
    resetRevisionPreflight();
  }
  resetPackageConfirmation();
  const currentTaskId = taskId.value;
  selectedPackageId.value = packageId;
  const accountId = auth.user.id;
  const token = detailGate.begin(accountId, currentTaskId);
  packageDetail.value = { status: "loading", data: null, error: null };
  try {
    const data = await getDailyContentPackage(currentTaskId, packageId);
    if (!auth.user || !detailGate.accepts(token, auth.user.id, taskId.value)) return;
    packageDetail.value = { status: "ready", data, error: null };
  } catch (error) {
    if (!auth.user || !detailGate.accepts(token, auth.user.id, taskId.value)) return;
    packageDetail.value = packageFailure(error, "内容包详情加载失败");
  }
}

async function reloadScriptHandoffPackage() {
  const packageId = selectedPackageId.value;
  if (!packageId) return;
  resetScriptHandoff();
  await loadPackageDetail(packageId);
}

function resetPackageState() {
  listGate.reset();
  detailGate.reset();
  resetRevisionPreflight();
  resetPackageConfirmation();
  selectedPackageId.value = null;
  packages.value = { status: "idle", data: null, error: null };
  packageDetail.value = { status: "idle", data: null, error: null };
}

async function confirmSelectedPackage() {
  const detail = packageDetail.value.data;
  if (
    !auth.user
    || !task.value
    || !detail
    || !canConfirmPackage.value
    || confirmingPackageId.value !== null
  ) return;
  const accountId = auth.user.id;
  const currentTaskId = task.value.id;
  const packageId = detail.id;
  const token = detailGate.begin(accountId, currentTaskId);
  confirmingPackageId.value = packageId;
  packageConfirmation.value = { status: "loading", error: null };
  try {
    const data = await confirmDailyContentPackage(currentTaskId, packageId);
    if (
      !auth.user
      || !detailGate.accepts(token, auth.user.id, taskId.value)
      || selectedPackageId.value !== packageId
    ) return;
    packageDetail.value = { status: "ready", data, error: null };
    if (packages.value.data) {
      packages.value = {
        status: "ready",
        data: {
          ...packages.value.data,
          items: packages.value.data.items.map((item) => item.id === packageId
            ? { ...item, status: data.status, confirmed_at: data.confirmed_at }
            : item),
        },
        error: null,
      };
    }
    resetRevisionPreflight();
    packageConfirmation.value = { status: "idle", error: null };
  } catch (error) {
    if (
      !auth.user
      || !detailGate.accepts(token, auth.user.id, taskId.value)
      || selectedPackageId.value !== packageId
    ) return;
    if (error instanceof PackageContractError || !axios.isAxiosError(error)) {
      packageConfirmation.value = {
        status: "failed",
        error: "服务端确认结果结构不完整，当前内容包未更新。",
      };
      return;
    }
    const status = packageConfirmationFailureStatus(error.response?.status);
    const messages: Record<PackageConfirmationFailureStatus, string> = {
      forbidden: "无权确认该内容包，已清除授权内容。",
      not_found: "内容包不存在或已不可用，请重新读取。",
      conflict: "内容包状态已变化，请重新读取后再操作。",
      invalid: "确认请求未被服务端接受，当前内容包未更新。",
      weak: "网络不稳定，当前只读内容包已保留，可安全重试。",
      failed: errorMessage(error, "内容包确认失败，请稍后重试。"),
    };
    if (status === "forbidden") {
      resetPackageState();
      packages.value = { status: "forbidden", data: null, error: messages.forbidden };
      return;
    }
    packageConfirmation.value = { status, error: messages[status] };
  } finally {
    if (
      auth.user
      && detailGate.accepts(token, auth.user.id, taskId.value)
      && selectedPackageId.value === packageId
    ) confirmingPackageId.value = null;
  }
}

async function submitScriptDraftHandoff() {
  const detail = packageDetail.value.data;
  if (
    !auth.user
    || !task.value
    || !detail
    || !canHandoffScript.value
    || scriptHandoffIntentKey.value !== null
  ) return;
  if (scriptHandoff.value.data) {
    await router.push(scriptHandoffRoute(scriptHandoff.value.data));
    return;
  }
  const accountId = auth.user.id;
  const currentTaskId = task.value.id;
  const packageId = detail.id;
  const topicId = task.value.topic_id;
  if (typeof topicId !== "number" || !Number.isInteger(topicId) || topicId < 1) return;
  const action = scriptHandoffIntentAction(currentTaskId, packageId);
  const fingerprint = scriptHandoffIntentFingerprint(currentTaskId, detail, topicId);
  let intent;
  try {
    intent = getIdempotencyIntent(accountId, action, fingerprint);
  } catch (error) {
    scriptHandoff.value = {
      status: "failed",
      data: null,
      error: error instanceof IdempotencyStorageError
        ? error.message
        : "无法安全保存分镜准备请求，请稍后重试。",
    };
    return;
  }
  const token = scriptHandoffGate.begin(accountId, currentTaskId);
  scriptHandoffIntentKey.value = intent.key;
  scriptHandoff.value = { status: "loading", data: null, error: null };
  try {
    const data = await createDailyContentScriptDraftHandoff(
      currentTaskId,
      detail,
      topicId,
      intent.key,
    );
    if (!scriptHandoffStillCurrent(token, accountId, currentTaskId, packageId, fingerprint)) return;
    scriptHandoff.value = {
      status: data.handoff_state === "script_draft_ready" ? "draft_ready" : "confirmed_ready",
      data,
      error: null,
    };
    clearIdempotencyIntent(accountId, action, intent);
    void router.push(scriptHandoffRoute(data)).catch(() => undefined);
  } catch (error) {
    if (!scriptHandoffStillCurrent(token, accountId, currentTaskId, packageId, fingerprint)) return;
    if (error instanceof ScriptDraftHandoffContractError || !axios.isAxiosError(error)) {
      scriptHandoff.value = {
        status: "failed",
        data: null,
        error: "服务端分镜准备结果结构不完整，未执行导航。",
      };
      return;
    }
    const status = scriptDraftHandoffFailureStatus(error.response?.status);
    const messages: Record<ScriptDraftHandoffFailureStatus, string> = {
      forbidden: "无权使用该内容包准备分镜，已清除授权内容。",
      not_found: "内容包不存在或已不可用，请重新读取。",
      conflict: "内容包或 Script 状态已变化，请重新读取后再操作。",
      invalid: "分镜准备请求未被服务端接受，请重新读取后再操作。",
      weak: "网络结果未知，内容包和同一请求键均已保留，可安全重试。",
      failed: errorMessage(error, "分镜准备结果未知，已保留同一请求键供安全重试。"),
    };
    if (status === "forbidden") {
      clearIdempotencyIntent(accountId, action, intent);
      scriptHandoffGate.reset();
      resetPackageState();
      packages.value = { status: "forbidden", data: null, error: messages[status] };
      scriptHandoff.value = { status, data: null, error: messages[status] };
      return;
    }
    if (["not_found", "conflict", "invalid"].includes(status)) {
      clearIdempotencyIntent(accountId, action, intent);
    }
    scriptHandoff.value = { status, data: null, error: messages[status] };
  } finally {
    if (scriptHandoffIntentKey.value === intent.key) scriptHandoffIntentKey.value = null;
  }
}

async function submitRevisionPreflight() {
  const detail = packageDetail.value.data;
  if (!auth.user || !task.value || !detail || !canPreflightRevision.value) return;
  const instruction = revisionInstruction.value;
  if (!instruction.trim() || instruction.trim().length > 1000) {
    revisionPreflight.value = { status: "invalid", data: null, error: "改稿指令需填写1—1000个字符。" };
    return;
  }
  const accountId = auth.user.id;
  const currentTaskId = task.value.id;
  const packageId = detail.id;
  const previous = revisionPreflight.value.data;
  const token = revisionGate.begin(accountId, currentTaskId);
  revisionPreflight.value = { status: "loading", data: previous, error: null };
  try {
    const data = await preflightDailyContentRevision(
      currentTaskId,
      packageId,
      detail.matrix_identity_version_id,
      detail.playbook_version_id,
      { revision_type: revisionType.value, instruction },
    );
    if (
      !auth.user
      || !revisionGate.accepts(token, auth.user.id, taskId.value)
      || selectedPackageId.value !== packageId
    ) return;
    revisionInstruction.value = data.instruction;
    revisionPreflight.value = { status: "passed", data, error: null };
  } catch (error) {
    if (
      !auth.user
      || !revisionGate.accepts(token, auth.user.id, taskId.value)
      || selectedPackageId.value !== packageId
    ) return;
    if (error instanceof RevisionPreflightContractError || !axios.isAxiosError(error)) {
      revisionPreflight.value = { status: "failed", data: null, error: "服务端预检结构不完整，已停止显示。" };
      return;
    }
    const status = revisionPreflightFailureStatus(error.response?.status);
    if (status === "forbidden") revisionInstruction.value = "";
    const messages: Record<Exclude<RevisionPreflightStatus, "idle" | "loading" | "passed">, string> = {
      forbidden: "无权执行该内容包的改稿预检。",
      not_found: "内容包不可用，请返回列表重新选择。",
      conflict: "内容包状态已变化，请重新读取后再预检。",
      invalid: "预检输入不符合服务端要求，请修正后重试。",
      weak: "网络不稳定，输入和上次预检结果已保留。",
      failed: errorMessage(error, "改稿预检失败，请稍后重试。"),
    };
    revisionPreflight.value = {
      status,
      data: status === "weak" ? previous : null,
      error: messages[status],
    };
  }
}

async function submitRevisionExecution() {
  const detail = packageDetail.value.data;
  if (
    !auth.user
    || !task.value
    || !detail
    || !canExecuteRevision.value
    || executingRevisionIntentKey.value !== null
  ) return;
  const accountId = auth.user.id;
  const currentTaskId = task.value.id;
  const packageId = detail.id;
  const instruction = revisionInstruction.value.trim();
  const action = revisionIntentAction(currentTaskId, packageId);
  const fingerprint = revisionIntentFingerprint(
    currentTaskId,
    detail,
    revisionType.value,
    instruction,
  );
  let intent;
  try {
    intent = getIdempotencyIntent(accountId, action, fingerprint);
  } catch (error) {
    revisionExecution.value = {
      status: "failed",
      data: null,
      error: error instanceof IdempotencyStorageError ? error.message : "无法安全保存改稿请求，请稍后重试。",
    };
    return;
  }
  const token = revisionExecutionGate.begin(accountId, currentTaskId);
  const previous = revisionExecution.value.data;
  executingRevisionIntentKey.value = intent.key;
  revisionExecution.value = { status: "loading", data: previous, error: null };
  let serverChild: MarketingContentPackageDetail | null = null;
  try {
    const response = await executeDailyContentRevision(
      currentTaskId,
      detail,
      {
        revision_type: revisionType.value,
        instruction,
        expected_parent_version: detail.version,
      },
      intent.key,
    );
    serverChild = validateRevisionExecutionDetail(response, {
      taskId: currentTaskId,
      parentPackageId: packageId,
      parentVersion: detail.version,
      targetId: detail.target_id,
      targetOrdinal: detail.target_ordinal,
      matrixIdentityVersionId: detail.matrix_identity_version_id,
      playbookVersionId: detail.playbook_version_id,
      revisionType: revisionType.value,
    });
    if (!revisionExecutionStillCurrent(token, accountId, currentTaskId, packageId, fingerprint)) return;
    revisionExecution.value = { status: "syncing", data: serverChild, error: null };
    const list = await listDailyContentPackages(currentTaskId);
    if (!revisionExecutionStillCurrent(token, accountId, currentTaskId, packageId, fingerprint)) return;
    const childNode = list.items.find((item) => item.id === serverChild?.id);
    if (
      !childNode
      || childNode.parent_package_id !== serverChild.parent_package_id
      || childNode.version !== serverChild.version
      || childNode.rewrite_type !== serverChild.rewrite_type
      || childNode.status !== serverChild.status
      || childNode.matrix_identity_version_id !== serverChild.matrix_identity_version_id
      || childNode.playbook_version_id !== serverChild.playbook_version_id
      || childNode.target_ordinal !== serverChild.target_ordinal
      || childNode.generation_type !== serverChild.generation_type
      || childNode.confirmed_at !== serverChild.confirmed_at
    ) throw new RevisionExecutionContractError();
    acceptPackageList(list);
    selectedIdentityVersionId.value = serverChild.matrix_identity_version_id;
    packageDetail.value = { status: "ready", data: serverChild, error: null };
    revisionExecution.value = { status: "succeeded", data: serverChild, error: null };
    selectedPackageId.value = serverChild.id;
    clearIdempotencyIntent(accountId, action, intent);
    resetRevisionPreflight();
  } catch (error) {
    if (!revisionExecutionStillCurrent(token, accountId, currentTaskId, packageId, fingerprint)) return;
    if (serverChild) {
      revisionExecution.value = {
        status: "sync_failed",
        data: serverChild,
        error: `服务端已返回新版本 #${serverChild.id}，版本树尚未刷新；请用同一请求安全重试读取。`,
      };
      return;
    }
    if (error instanceof RevisionExecutionContractError || error instanceof PackageContractError || !axios.isAxiosError(error)) {
      revisionExecution.value = { status: "failed", data: null, error: "服务端改稿结果结构不完整，未更新版本树。" };
      return;
    }
    const status = revisionExecutionFailureStatus(error.response?.status);
    const messages: Record<RevisionExecutionFailureStatus, string> = {
      forbidden: "无权执行该内容包的改稿，已清除授权内容。",
      not_found: "父内容包不存在或已不可用，请重新读取。",
      conflict: "父内容包状态或版本已变化，请重新读取后再预检。",
      invalid: "改稿请求未被服务端接受，请修正指令并重新预检。",
      weak: "网络结果未知，父包、输入与请求键均已保留，可安全重试。",
      failed: errorMessage(error, "改稿结果未知，已保留同一请求键供安全重试。"),
    };
    if (status === "forbidden") {
      clearIdempotencyIntent(accountId, action, intent);
      resetPackageState();
      packages.value = { status: "forbidden", data: null, error: messages[status] };
      revisionExecution.value = { status, data: null, error: messages[status] };
      return;
    }
    revisionExecution.value = { status, data: null, error: messages[status] };
  } finally {
    if (executingRevisionIntentKey.value === intent.key) executingRevisionIntentKey.value = null;
  }
}

async function reloadRevisionExecutionParent() {
  resetRevisionExecution();
  await reloadRevisionParent();
}

async function reloadRevisionParent() {
  if (!selectedPackageId.value) return;
  const packageId = selectedPackageId.value;
  resetRevisionPreflight(false);
  await Promise.all([store.loadTask(taskId.value), loadPackages(), loadPackageDetail(packageId)]);
}

async function act(action: "queue" | "retry") {
  if (!task.value || acting.value || !auth.user) return;
  const accountId = auth.user.id;
  acting.value = true;
  try {
    const fingerprint = `${action}:${task.value.id}:${task.value.status}`;
    const intent = getIdempotencyIntent(accountId, action, fingerprint);
    const data = action === "queue"
      ? await queueDailyContentTask(task.value.id, intent.key)
      : await retryDailyContentTask(task.value.id, intent.key);
    if (auth.user?.id !== accountId) return;
    clearIdempotencyIntent(accountId, action, intent);
    store.acceptTask(data);
  } catch (error) {
    if (auth.user?.id !== accountId) return;
    showToast({
      type: "fail",
      message: error instanceof IdempotencyStorageError
        ? error.message
        : errorMessage(error, action === "queue" ? "任务排队失败" : "任务重试失败"),
    });
  } finally { acting.value = false; }
}

watch([() => auth.user?.id, () => route.params.id], ([accountId]) => {
  resetScriptHandoff();
  resetRevisionExecution();
  resetPackageState();
  selectedIdentityVersionId.value = null;
  if (accountId && Number.isInteger(taskId.value) && taskId.value > 0) {
    store.loadTask(taskId.value);
    loadPackages();
  }
}, { immediate: true });

watch(selectedPackageId, (packageId) => {
  if (packageId !== scriptHandoff.value.data?.package_id) resetScriptHandoff();
  if (packageId !== revisionExecution.value.data?.id) resetRevisionExecution();
});

watch([
  () => packageDetail.value.data?.version,
  () => packageDetail.value.data?.matrix_identity_version_id,
  () => task.value?.topic_id,
], () => resetScriptHandoff());
</script>

<template>
  <ZyTopBar title="矩阵日更任务" />
  <main class="page page--detail task-page">
    <CapabilityNotice v-if="!Number.isInteger(taskId) || taskId < 1" tone="danger" title="任务编号无效" description="请返回内容页重新进入。" />
    <van-skeleton v-else-if="store.task.status === 'loading' && !task" :row="7" class="surface loading" />
    <CapabilityNotice v-else-if="store.task.status === 'forbidden'" tone="danger" title="无权读取该任务" description="服务端未返回任务内容。" />
    <CapabilityNotice v-else-if="store.task.status === 'failed' && !task" tone="warning" title="任务读取失败" :description="store.task.error || '请检查网络后重试。'" action-label="重试" @action="store.loadTask(taskId)" />

    <template v-if="task">
      <CapabilityNotice v-if="store.task.status === 'failed'" tone="warning" title="网络不稳定" description="正在显示最近一次成功读取的结果；状态操作已暂停。" action-label="恢复网络后重试" @action="store.loadTask(taskId)" />
      <section class="task-summary surface">
        <header><span>任务 #{{ task.id }}</span><strong>{{ task.status }}</strong></header>
        <h1>{{ task.brief }}</h1>
        <dl>
          <div><dt>任务日期</dt><dd>{{ task.task_date }}</dd></div>
          <div><dt>规则版本ID</dt><dd>{{ task.playbook_version_id }}</dd></div>
          <div><dt>当前步骤</dt><dd>{{ task.current_step || '—' }}</dd></div>
          <div><dt>重试次数</dt><dd>{{ task.retry_count }}</dd></div>
        </dl>
      </section>

      <section v-if="task.status === 'failed' || task.status === 'partial'" class="recovery surface">
        <h2>{{ task.status === 'partial' ? '部分结果' : '执行失败' }}</h2>
        <p><strong>失败步骤：</strong>{{ task.error_step || '本次未返回失败步骤' }}</p>
        <p><strong>失败原因：</strong>{{ task.error_summary || '本次未返回失败原因' }}</p>
        <p><strong>已有结果：</strong>{{ Object.keys(task.checkpoint_json).length ? '服务端已保留检查点' : '尚未产生' }}</p>
      </section>

      <section class="snapshot surface">
        <h2>知识库 revision 快照</h2>
        <p v-if="!task.knowledge_snapshots.length">本任务未选择知识库。</p>
        <ul v-else><li v-for="item in task.knowledge_snapshots" :key="item.id">{{ item.knowledge_base_name }} · revision {{ item.revision }}</li></ul>
        <small>本次未返回引用明细；选择快照不等于实际引用。</small>
      </section>

      <section class="packages surface">
        <header>
          <div><h2>内容包</h2><small>任务级引用未加载；仅展开真实包详情后显示实际引用。</small></div>
          <van-button size="small" plain :loading="packages.status === 'loading'" :disabled="revisionExecutionUnknown" @click="loadPackages">刷新</van-button>
        </header>
        <van-skeleton v-if="packages.status === 'loading'" :row="3" />
        <CapabilityNotice v-else-if="packages.status === 'forbidden'" tone="danger" title="无权读取内容包" :description="packages.error || '服务端未返回内容包。'" />
        <CapabilityNotice v-else-if="packages.status === 'failed' && !packages.data" tone="warning" title="内容包加载失败" :description="packages.error || '请检查网络后重试。'" action-label="重试" @action="loadPackages" />
        <p v-else-if="packages.status === 'empty'" class="package-empty">当前任务尚未生成内容包。</p>
        <div v-else-if="packages.data && selectedPackageVersionTree" class="package-version-browser">
          <CapabilityNotice
            v-if="packageTreeWeak"
            tone="warning"
            title="网络不稳定"
            :description="packages.error || '已保留最近一次账号版本树。'"
            action-label="恢复后重试"
            @action="loadPackages"
          />
          <p v-if="task.status === 'partial'" class="package-partial-note">部分任务：仅展示服务端已返回的账号和版本，未完成目标不作推断。</p>
          <label class="package-account-select">
            <span>账号版本树 · {{ packageVersionTrees.length }} 个已返回账号</span>
            <select
              :value="selectedIdentityVersionId || ''"
              :disabled="packageTreeWeak || revisionExecutionUnknown || store.task.status === 'failed'"
              @change="selectPackageIdentity"
            >
              <option
                v-for="tree in packageVersionTrees"
                :key="tree.matrix_identity_version_id"
                :value="tree.matrix_identity_version_id"
              >
                {{ tree.identity.name_snapshot }} · 身份版本 #{{ tree.matrix_identity_version_id }}
              </option>
            </select>
          </label>
          <div class="package-version-tree" role="list" :aria-label="`${selectedPackageVersionTree.identity.name_snapshot} 的只读内容包版本树`">
            <header>
              <div>
                <strong>{{ selectedPackageVersionTree.identity.name_snapshot }}</strong>
                <small>{{ selectedPackageVersionTree.identity.platform }} · 目标 {{ selectedPackageVersionTree.target_ordinal + 1 }}</small>
              </div>
              <small>只读父子链</small>
            </header>
            <button
              v-for="item in selectedPackageVersionTree.nodes"
              :key="item.package.id"
              class="package-row"
              :class="{ selected: selectedPackageId === item.package.id, child: item.depth > 0 }"
              type="button"
              role="listitem"
              :disabled="packageTreeWeak || revisionExecutionUnknown || store.task.status === 'failed'"
              @click="loadPackageDetail(item.package.id)"
            >
              <span>
                <strong>{{ item.depth === 0 ? '父链起点' : `子版本 v${item.package.version}` }} · 包 #{{ item.package.id }}</strong>
                <small>{{ item.package.parent_package_id ? `parent_package_id #${item.package.parent_package_id}` : 'parent_package_id —' }}</small>
              </span>
              <span>
                <b>{{ item.package.status }}</b>
                <small>{{ item.package.generation_type }} · {{ item.package.rewrite_type || '无改稿类型' }}</small>
              </span>
            </button>
          </div>
        </div>
      </section>

      <section v-if="selectedPackageId" class="package-detail surface">
        <van-skeleton v-if="packageDetail.status === 'loading'" :row="5" />
        <CapabilityNotice v-else-if="packageDetail.status === 'forbidden'" tone="danger" title="无权读取包详情" :description="packageDetail.error || '服务端未返回详情。'" />
        <CapabilityNotice v-else-if="packageDetail.status === 'failed'" tone="warning" title="包详情不可用" :description="packageDetail.error || '请重试。'" action-label="重试" @action="loadPackageDetail(selectedPackageId)" />
        <template v-else-if="packageDetail.data">
          <header><div><h2>包 #{{ packageDetail.data.id }}</h2><small>目标 {{ packageDetail.data.target_ordinal + 1 }} · v{{ packageDetail.data.version }} · {{ packageDetail.data.parent_package_id ? `父包 #${packageDetail.data.parent_package_id}` : '原始包' }}</small></div><strong>{{ packageDetail.data.status }}</strong></header>
          <p v-if="packageDetail.data.status === 'confirmed' && packageDetail.data.confirmed_at" class="package-confirmed-at">服务端确认时间：{{ packageDetail.data.confirmed_at }}</p>
          <div v-if="canConfirmPackage && packageConfirmation.status !== 'weak' && !revisionExecutionUnknown" class="package-confirmation">
            <van-button
              block
              type="primary"
              class="package-confirm-button"
              :loading="confirmingPackageId === packageDetail.data.id"
              :disabled="confirmingPackageId !== null"
              @click="confirmSelectedPackage"
            >
              人工确认
            </van-button>
          </div>
          <CapabilityNotice v-if="packageConfirmation.status === 'not_found'" tone="warning" title="内容包不可用" :description="packageConfirmation.error || ''" action-label="重新读取" @action="loadPackageDetail(packageDetail.data.id)" />
          <CapabilityNotice v-else-if="packageConfirmation.status === 'conflict'" tone="warning" title="内容包状态已变化" :description="packageConfirmation.error || ''" action-label="重新读取" @action="loadPackageDetail(packageDetail.data.id)" />
          <CapabilityNotice v-else-if="packageConfirmation.status === 'invalid'" tone="warning" title="人工确认未执行" :description="packageConfirmation.error || ''" />
          <CapabilityNotice v-else-if="packageConfirmation.status === 'weak'" tone="warning" title="网络不稳定" :description="packageConfirmation.error || ''" action-label="恢复后重试" @action="confirmSelectedPackage" />
          <CapabilityNotice v-else-if="packageConfirmation.status === 'failed'" tone="warning" title="人工确认失败" :description="packageConfirmation.error || ''" action-label="重试" @action="confirmSelectedPackage" />
          <pre>{{ detailContent }}</pre>
          <div class="citations">
            <h3>实际引用 {{ packageDetail.data.actual_citation_count }}</h3>
            <p v-if="!packageDetail.data.citations.length">该内容包未使用知识库引用。</p>
            <article v-for="citation in packageDetail.data.citations" :key="citation.id">
              <strong>{{ citation.source_label }}</strong>
              <p>{{ citation.excerpt }}</p>
              <small>知识库 revision {{ citation.knowledge_base_revision }} · 使用片段 {{ citation.used_fragment_count }}/{{ citation.matched_fragment_count }}</small>
            </article>
          </div>
          <section
            v-if="canHandoffScript || scriptHandoff.status !== 'idle'"
            class="script-handoff"
            aria-labelledby="script-handoff-title"
          >
            <h3 id="script-handoff-title">内容包转分镜</h3>
            <van-button
              v-if="canHandoffScript"
              block
              type="primary"
              class="script-handoff-button"
              :loading="scriptHandoffIntentKey !== null"
              loading-text="正在准备分镜"
              :disabled="scriptHandoffIntentKey !== null"
              @click="submitScriptDraftHandoff"
            >
              {{ scriptHandoff.status === 'draft_ready'
                ? '继续编辑分镜'
                : scriptHandoff.status === 'confirmed_ready'
                  ? '进入视频制作'
                  : '进入分镜准备' }}
            </van-button>
            <p
              v-if="scriptHandoff.status === 'loading'"
              class="script-handoff-boundary"
              role="status"
              aria-live="polite"
            >
              正在由服务端创建或复用 Script，请勿重复提交。
            </p>
            <p class="script-handoff-boundary">
              服务端仅创建或复用 Script；不会创建 VideoTask、调用模型、计费、进入队列、发布或部署。
            </p>
            <CapabilityNotice v-if="scriptHandoff.status === 'forbidden'" tone="danger" title="无权准备分镜" :description="scriptHandoff.error || ''" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'not_found'" class="script-handoff-retry" tone="warning" title="内容包不可用" :description="scriptHandoff.error || ''" action-label="重新读取" @action="reloadScriptHandoffPackage" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'conflict'" class="script-handoff-retry" tone="warning" title="内容包状态已变化" :description="scriptHandoff.error || ''" action-label="重新读取" @action="reloadScriptHandoffPackage" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'invalid'" class="script-handoff-retry" tone="warning" title="分镜准备未执行" :description="scriptHandoff.error || ''" action-label="重新读取" @action="reloadScriptHandoffPackage" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'weak'" class="script-handoff-retry" tone="warning" title="网络结果未知" :description="scriptHandoff.error || ''" action-label="使用同一请求键重试" @action="submitScriptDraftHandoff" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'failed'" class="script-handoff-retry" tone="warning" title="分镜准备结果未确认" :description="scriptHandoff.error || ''" action-label="使用同一请求键重试" @action="submitScriptDraftHandoff" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'draft_ready' && scriptHandoff.data" tone="info" title="Script 草稿已验证" :description="`Script #${scriptHandoff.data.script_id} 仅可继续编辑分镜。`" />
            <CapabilityNotice v-else-if="scriptHandoff.status === 'confirmed_ready' && scriptHandoff.data" tone="info" title="Script 已确认" :description="`Script #${scriptHandoff.data.script_id} 可进入视频制作；尚未创建 VideoTask。`" />
          </section>
          <section class="revision-preflight" aria-labelledby="revision-preflight-title">
            <h3 id="revision-preflight-title">类型化改稿预检</h3>
            <CapabilityNotice
              v-if="revisionExecution.status === 'succeeded' && revisionExecution.data"
              tone="info"
              title="服务端已返回新版本"
              :description="`子包 #${revisionExecution.data.id} 已进入版本树；原稿未被覆盖，本操作不是发布。`"
            />
            <CapabilityNotice
              v-if="!canPreflightRevision"
              tone="warning"
              title="当前内容包不可预检改稿"
              description="只有已确认、确认时间完整且对应目标已完成的内容包可以预检；部分任务仅开放已完成目标。"
            />
            <template v-else>
              <div class="revision-form">
                <label>
                  <span>改稿类型</span>
                  <select v-model="revisionType" :disabled="revisionPreflight.status === 'loading' || revisionExecutionUnknown || store.task.status === 'failed'" @change="changeRevisionIntent">
                    <option value="condense">精简压缩</option>
                    <option value="stronger_hook">强化三秒钩子</option>
                    <option value="audience_resonance">增强受众共鸣</option>
                    <option value="refresh">翻新表达</option>
                  </select>
                </label>
                <label>
                  <span>改稿指令</span>
                  <textarea
                    v-model="revisionInstruction"
                    maxlength="1000"
                    rows="4"
                    :disabled="revisionPreflight.status === 'loading' || revisionExecutionUnknown || store.task.status === 'failed'"
                    placeholder="说明需要调整的重点，不会覆盖原内容包"
                    @input="changeRevisionIntent"
                  />
                  <small>{{ revisionInstruction.length }}/1000</small>
                </label>
                <van-button
                  block
                  type="primary"
                  :loading="revisionPreflight.status === 'loading'"
                  :disabled="revisionExecutionUnknown || store.task.status === 'failed' || !revisionInstruction.trim()"
                  @click="submitRevisionPreflight"
                >
                  仅执行预检
                </van-button>
                <p class="revision-boundary">本次只验证请求；不会保存、排队或生成内容。</p>
              </div>

              <CapabilityNotice v-if="revisionPreflight.status === 'forbidden'" tone="danger" title="无权执行改稿预检" :description="revisionPreflight.error || ''" />
              <CapabilityNotice v-else-if="revisionPreflight.status === 'not_found'" tone="warning" title="内容包不可用" :description="revisionPreflight.error || ''" action-label="重新读取" @action="reloadRevisionParent" />
              <CapabilityNotice v-else-if="revisionPreflight.status === 'conflict'" tone="warning" title="内容包状态已变化" :description="revisionPreflight.error || ''" action-label="重新读取" @action="reloadRevisionParent" />
              <CapabilityNotice v-else-if="revisionPreflight.status === 'invalid'" tone="warning" title="请修正预检输入" :description="revisionPreflight.error || ''" />
              <CapabilityNotice v-else-if="revisionPreflight.status === 'weak'" tone="warning" title="网络不稳定" :description="revisionPreflight.error || ''" action-label="恢复后重试" @action="submitRevisionPreflight" />
              <CapabilityNotice v-else-if="revisionPreflight.status === 'failed'" tone="warning" title="改稿预检失败" :description="revisionPreflight.error || ''" action-label="重试" @action="submitRevisionPreflight" />

              <div v-if="canExecuteRevision || revisionExecution.status !== 'idle'" class="revision-execution">
                <van-button
                  v-if="canExecuteRevision"
                  block
                  type="primary"
                  class="revision-execute-button"
                  :loading="executingRevisionIntentKey !== null"
                  loading-text="正在生成新版本"
                  :disabled="executingRevisionIntentKey !== null"
                  @click="submitRevisionExecution"
                >
                  生成新版本
                </van-button>
                <p
                  v-if="revisionExecution.status === 'loading' || revisionExecution.status === 'syncing'"
                  class="revision-boundary"
                  role="status"
                  aria-live="polite"
                >
                  {{ revisionExecution.status === 'loading' ? '正在生成新版本，请勿重复提交。' : '服务端已返回新版本，正在刷新版本树。' }}
                </p>
                <p class="revision-boundary">执行后由服务端创建真实子版本；不会覆盖原稿，本操作不是发布。</p>
                <CapabilityNotice v-if="revisionExecution.status === 'not_found'" tone="warning" title="父内容包不可用" :description="revisionExecution.error || ''" action-label="重新读取" @action="reloadRevisionExecutionParent" />
                <CapabilityNotice v-else-if="revisionExecution.status === 'conflict'" tone="warning" title="父内容包状态已变化" :description="revisionExecution.error || ''" action-label="重新读取" @action="reloadRevisionExecutionParent" />
                <CapabilityNotice v-else-if="revisionExecution.status === 'invalid'" tone="warning" title="请修正改稿指令" :description="revisionExecution.error || ''" />
                <CapabilityNotice v-else-if="revisionExecution.status === 'weak'" tone="warning" title="网络结果未知" :description="revisionExecution.error || ''" action-label="使用同一请求键重试" @action="submitRevisionExecution" />
                <CapabilityNotice v-else-if="revisionExecution.status === 'failed'" tone="warning" title="改稿结果未确认" :description="revisionExecution.error || ''" action-label="使用同一请求键重试" @action="submitRevisionExecution" />
                <CapabilityNotice v-else-if="revisionExecution.status === 'sync_failed'" tone="warning" title="版本树尚未刷新" :description="revisionExecution.error || ''" action-label="使用同一请求键重试读取" @action="submitRevisionExecution" />
              </div>

              <div v-if="revisionPreflight.data" class="revision-summary">
                <h4>{{ revisionPreflight.status === 'passed' ? '预检通过' : '上次预检结果' }}</h4>
                <p v-if="revisionPreflight.status === 'loading'">正在重新预检，以下为上次返回的只读事实。</p>
                <div class="revision-facts">
                  <span>父包 #{{ revisionPreflight.data.parent_package_id }}</span>
                  <span>{{ revisionPreflight.data.revision_type }}</span>
                  <span>拟议状态：{{ revisionPreflight.data.proposed_status }}</span>
                </div>
                <p>{{ revisionPreflight.data.instruction }}</p>
                <strong v-if="revisionExecution.data">服务端已返回子版本 #{{ revisionExecution.data.id }}</strong>
                <strong v-else-if="['weak', 'failed'].includes(revisionExecution.status)">子版本结果未知</strong>
                <strong v-else>尚未创建子版本</strong>
                <small v-if="revisionExecution.data">仅以服务端详情为准；版本树刷新完成前不拼接子版本。</small>
                <small v-else-if="['weak', 'failed'].includes(revisionExecution.status)">保留同一请求键重试，不推断是否创建。</small>
                <small v-else>不会保存、排队或生成内容。</small>
              </div>
            </template>
          </section>
        </template>
      </section>

      <div class="actions">
        <van-button v-if="task.status === 'draft'" type="primary" round :loading="acting" :disabled="store.task.status === 'failed'" @click="act('queue')">进入队列</van-button>
        <van-button v-if="canRetry" type="primary" round :loading="acting" :disabled="store.task.status === 'failed'" @click="act('retry')">{{ task.status === 'partial' ? '重试未完成步骤' : '重新排队' }}</van-button>
        <van-button round :disabled="store.task.status === 'loading'" @click="store.loadTask(taskId)">刷新状态</van-button>
      </div>
    </template>
  </main>
</template>

<style scoped>
.task-page { display: grid; gap: 16px; width: 100%; max-width: 760px; margin: 0 auto; }
.task-page > * { min-width: 0; }
.loading, .task-summary, .recovery, .snapshot, .packages, .package-detail { padding: 14px; }
.task-summary header { display: flex; justify-content: space-between; gap: 12px; color: var(--zy-color-brand); }
.task-summary h1 { margin: 12px 0; overflow-wrap: anywhere; color: var(--zy-color-ink); font-size: 18px; }
dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 0; }
dt { color: var(--zy-color-muted); font-size: 11px; } dd { margin: 2px 0 0; overflow-wrap: anywhere; color: var(--zy-color-ink); }
h2 { margin: 0 0 8px; color: var(--zy-color-ink); font-size: 15px; }
.recovery p, .snapshot p, .snapshot ul { margin: 6px 0; padding-left: 0; overflow-wrap: anywhere; }
.snapshot li { margin-left: 18px; }
.snapshot small { color: var(--zy-color-warning); font-weight: 650; }
.packages > header, .package-detail > header { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.packages header small, .package-detail header small { display: block; margin-top: 3px; color: var(--zy-color-muted); }
.package-empty { margin: 12px 0 0; color: var(--zy-color-muted); }
.package-version-browser, .package-version-tree { display: grid; gap: 10px; min-width: 0; margin-top: 12px; }
.package-account-select { display: grid; gap: 6px; min-width: 0; color: var(--zy-color-ink); font-size: 13px; font-weight: 650; }
.package-account-select select { box-sizing: border-box; width: 100%; min-width: 0; min-height: 44px; padding: 0 10px; border: 1px solid var(--zy-color-line); border-radius: var(--zy-radius-sm); background: var(--zy-color-surface); color: var(--zy-color-text); font: inherit; }
.package-partial-note { margin: 0; overflow-wrap: anywhere; color: var(--zy-color-warning); font-size: 12px; }
.package-version-tree > header { display: flex; justify-content: space-between; gap: 10px; min-width: 0; padding-left: 10px; border-left: 2px solid var(--zy-color-brand); }
.package-version-tree > header > * { min-width: 0; overflow-wrap: anywhere; }
.package-version-tree > header small { display: block; color: var(--zy-color-muted); font-weight: 400; }
.package-row { display: flex; justify-content: space-between; gap: 12px; width: 100%; min-height: 58px; padding: 10px 12px; border: 1px solid var(--zy-color-line); border-radius: var(--zy-radius-sm); background: transparent; color: var(--zy-color-text); text-align: left; }
.package-row.child { width: calc(100% - 12px); margin-left: 12px; border-left: 2px solid var(--zy-color-line); }
.package-row.selected { border-color: var(--zy-color-brand); background: var(--zy-color-brand-soft); }
.package-row > span { min-width: 0; overflow-wrap: anywhere; }
.package-row > span:last-child { text-align: right; }
.package-row small { display: block; color: var(--zy-color-muted); }
.package-row b { color: var(--zy-color-brand); font-size: 12px; }
.package-confirmed-at { margin: 10px 0 0; overflow-wrap: anywhere; color: var(--zy-color-muted); font-size: 12px; }
.package-confirmation { margin-top: 12px; }
.package-confirm-button { min-height: 44px; }
.package-detail pre { overflow-x: auto; margin: 12px 0; padding: 12px; border-radius: var(--zy-radius-sm); background: var(--zy-color-surface-2); white-space: pre-wrap; overflow-wrap: anywhere; }
.citations h3 { margin: 12px 0 8px; font-size: 14px; }
.citations article { padding: 10px 0; border-top: 1px solid var(--zy-color-line); }
.citations p { margin: 4px 0; overflow-wrap: anywhere; }
.citations small { color: var(--zy-color-muted); }
.script-handoff { display: grid; gap: 12px; min-width: 0; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--zy-color-line); }
.script-handoff h3 { margin: 0; color: var(--zy-color-ink); font-size: 14px; }
.script-handoff-button { min-height: 44px; }
.script-handoff-retry :deep(.van-button) { min-height: 44px; }
.script-handoff-boundary { margin: 0; overflow-wrap: anywhere; color: var(--zy-color-muted); font-size: 12px; line-height: 1.6; text-align: center; }
.revision-preflight { display: grid; gap: 12px; min-width: 0; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--zy-color-line); }
.revision-preflight h3, .revision-preflight h4 { margin: 0; color: var(--zy-color-ink); font-size: 14px; }
.revision-form, .revision-execution { display: grid; gap: 12px; min-width: 0; }
.revision-form label { display: grid; gap: 6px; min-width: 0; color: var(--zy-color-ink); font-size: 13px; font-weight: 650; }
.revision-form select, .revision-form textarea { box-sizing: border-box; width: 100%; min-width: 0; border: 1px solid var(--zy-color-line); border-radius: var(--zy-radius-sm); background: var(--zy-color-surface); color: var(--zy-color-text); font: inherit; }
.revision-form select { min-height: 44px; padding: 0 10px; }
.revision-form textarea { min-height: 104px; padding: 10px; line-height: 1.6; resize: vertical; overflow-wrap: anywhere; }
.revision-form label small { justify-self: end; color: var(--zy-color-muted); font-weight: 400; }
.revision-boundary, .revision-summary p { margin: 0; overflow-wrap: anywhere; color: var(--zy-color-muted); font-size: 12px; line-height: 1.6; }
.revision-boundary { text-align: center; }
.revision-execute-button { min-height: 44px; }
.revision-summary { display: grid; gap: 8px; min-width: 0; padding: 12px; border-radius: var(--zy-radius-sm); background: var(--zy-color-surface-2); }
.revision-facts { display: flex; gap: 6px; flex-wrap: wrap; }
.revision-facts span { max-width: 100%; padding: 4px 8px; border-radius: 999px; background: var(--zy-color-surface); overflow-wrap: anywhere; color: var(--zy-color-muted); font-size: 11px; }
.revision-summary strong { color: var(--zy-color-warning); font-size: 13px; }
.revision-summary small { display: block; color: var(--zy-color-muted); overflow-wrap: anywhere; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; }
@media (max-width: 389px) { dl { grid-template-columns: 1fr; } .actions { flex-direction: column; } }
</style>
