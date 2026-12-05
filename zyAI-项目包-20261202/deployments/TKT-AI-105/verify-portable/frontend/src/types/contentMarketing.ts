export type DefinitionStatus = "draft" | "active" | "inactive" | "archived";

export type AsyncResource<T> =
  | { status: "idle"; data: null; error: null }
  | { status: "loading"; data: T | null; error: null }
  | { status: "ready"; data: T; error: null }
  | { status: "empty"; data: T; error: null }
  | { status: "forbidden"; data: null; error: string }
  | { status: "failed"; data: T | null; error: string };

export interface ContentPlaybookVersion {
  readonly id: number;
  readonly playbook_id: number;
  readonly version: number;
  readonly rules_json: Readonly<Record<string, unknown>>;
  readonly change_summary: string;
  readonly created_at: string;
}

export interface ContentPlaybook {
  id: number;
  name: string;
  description: string;
  industry_key: string;
  preset_key: string | null;
  status: DefinitionStatus;
  latest_version: ContentPlaybookVersion;
  created_at: string;
  updated_at: string;
}

export interface ContentPlaybookList {
  items: ContentPlaybook[];
  total: number;
}

export interface MatrixIdentityProfile {
  positioning: string;
  persona: string;
  tone: string;
  audience: string;
  columns: string[];
  ctas: string[];
}

export type MatrixPlatform = "unbound" | "douyin" | "kuaishou" | "wechat";

export interface MatrixIdentityVersion {
  readonly id: number;
  readonly matrix_identity_id: number;
  readonly social_account_id: number | null;
  readonly version: number;
  readonly name_snapshot: string;
  readonly platform: MatrixPlatform;
  readonly profile_json: Readonly<Record<string, unknown>>;
  readonly account_snapshot_json: Readonly<Record<string, unknown>>;
  readonly created_at: string;
}

export interface MatrixIdentity {
  id: number;
  name: string;
  status: DefinitionStatus;
  latest_version: MatrixIdentityVersion;
  created_at: string;
  updated_at: string;
}

export interface MatrixIdentityList {
  items: MatrixIdentity[];
  total: number;
}

export interface KnowledgeRevisionSelection {
  knowledge_base_id: number;
  revision: number;
}

export type DailyTaskStatus =
  | "draft"
  | "queued"
  | "running"
  | "partial"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface DailyTaskCreateInput {
  task_date: string;
  brief: string;
  playbook_version_id: number;
  matrix_identity_version_ids: number[];
  knowledge_selections: KnowledgeRevisionSelection[];
  topic_id?: number | null;
  input_json?: Record<string, unknown>;
  generation_params_json?: Record<string, unknown>;
}

export interface DailyTaskTarget {
  id: number;
  matrix_identity_version_id: number;
  ordinal: number;
  status: string;
  current_step: string | null;
  error_summary: string | null;
  retry_count: number;
  created_at: string;
  updated_at: string;
}

export interface DailyTaskKnowledgeSnapshot {
  id: number;
  knowledge_base_id: number;
  knowledge_base_name: string;
  revision: number;
  selected_at: string;
}

export interface DailyContentTask {
  id: number;
  playbook_version_id: number;
  topic_id: number | null;
  task_date: string;
  brief: string;
  status: DailyTaskStatus;
  input_json: Record<string, unknown>;
  generation_params_json: Record<string, unknown>;
  checkpoint_json: Record<string, unknown>;
  current_step: string | null;
  error_step: string | null;
  error_summary: string | null;
  retry_count: number;
  targets: DailyTaskTarget[];
  knowledge_snapshots: DailyTaskKnowledgeSnapshot[];
  citation_state: "not_loaded";
  citations: null;
  actual_citation_count: null;
  created_at: string;
  updated_at: string;
}

export interface ContentPackageIdentitySnapshot {
  matrix_identity_version_id: number;
  matrix_identity_id: number;
  version: number;
  name_snapshot: string;
  platform: string;
  profile: {
    positioning: string | null;
    persona: string | null;
    tone: string | null;
    audience: string | null;
    columns: string[] | null;
    ctas: string[] | null;
  };
  account: {
    platform_nickname: string | null;
    platform_avatar: string | null;
    status: string | null;
  };
  created_at: string;
}

export interface MarketingContentPackageNode {
  id: number;
  task_id: number;
  target_id: number;
  target_ordinal: number;
  matrix_identity_version_id: number;
  playbook_version_id: number;
  parent_package_id: number | null;
  version: number;
  generation_type: string;
  rewrite_type: string | null;
  status: string;
  identity: ContentPackageIdentitySnapshot;
  generated_dimensions_state: "not_loaded";
  content_angle: null;
  opening_hook: null;
  tone: null;
  cta: null;
  citation_state: "not_loaded";
  citations: null;
  actual_citation_count: null;
  created_at: string;
  confirmed_at: string | null;
}

export interface MarketingContentPackageList {
  items: MarketingContentPackageNode[];
  total: number;
  page: number;
  page_size: number;
}

export interface ContentCitation {
  id: number;
  generation_id: string;
  knowledge_base_id: number;
  knowledge_base_revision: number;
  knowledge_document_id: number;
  knowledge_chunk_id: number;
  source_label: string;
  excerpt: string;
  matched_fragment_count: number;
  used_fragment_count: number;
  created_at: string;
}

export interface MarketingContentPackageDetail extends Omit<
  MarketingContentPackageNode,
  "citation_state" | "citations" | "actual_citation_count"
> {
  content_json: Record<string, unknown>;
  generation_params_json: Record<string, unknown>;
  compliance_json: Record<string, unknown>;
  similarity_json: Record<string, unknown>;
  citation_state: "loaded";
  citations: ContentCitation[];
  actual_citation_count: number;
}

export type PackageConfirmationFailureStatus =
  | "forbidden"
  | "not_found"
  | "conflict"
  | "invalid"
  | "weak"
  | "failed";

export function packageConfirmationFailureStatus(
  status: number | undefined,
): PackageConfirmationFailureStatus {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
}

export function canConfirmMarketingContentPackage(
  taskStatus: DailyTaskStatus,
  targetStatus: string | undefined,
  packageStatus: string,
  confirmedAt: string | null,
): boolean {
  return ["partial", "succeeded"].includes(taskStatus)
    && targetStatus === "succeeded"
    && packageStatus === "ready_for_review"
    && confirmedAt === null;
}

export interface MarketingContentScriptDraftHandoffResponse {
  handoff_state: "script_draft_ready" | "script_confirmed_ready";
  persisted: true;
  requires_script_plan: boolean;
  video_task_created: false;
  queued: false;
  generated: false;
  package_id: number;
  package_version: number;
  task_id: number;
  topic_id: number;
  matrix_identity_version_id: number;
  script_id: number;
  script_status: "draft" | "confirmed";
}

export interface ScriptDraftHandoffExpectation {
  taskId: number;
  packageId: number;
  packageVersion: number;
  topicId: number;
  matrixIdentityVersionId: number;
}

export type ScriptDraftHandoffFailureStatus =
  | "forbidden"
  | "not_found"
  | "conflict"
  | "invalid"
  | "weak"
  | "failed";

export class ScriptDraftHandoffContractError extends Error {
  constructor() {
    super("Script draft handoff response is invalid");
    this.name = "ScriptDraftHandoffContractError";
  }
}

const scriptDraftHandoffResponseKeys = [
  "handoff_state",
  "persisted",
  "requires_script_plan",
  "video_task_created",
  "queued",
  "generated",
  "package_id",
  "package_version",
  "task_id",
  "topic_id",
  "matrix_identity_version_id",
  "script_id",
  "script_status",
] as const;

function scriptDraftHandoffPositiveInteger(value: unknown): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    throw new ScriptDraftHandoffContractError();
  }
  return value;
}

export function parseScriptDraftHandoffResponse(
  value: unknown,
  expected: ScriptDraftHandoffExpectation,
): MarketingContentScriptDraftHandoffResponse {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ScriptDraftHandoffContractError();
  }
  const source = value as Record<string, unknown>;
  if (
    Object.keys(source).length !== scriptDraftHandoffResponseKeys.length
    || scriptDraftHandoffResponseKeys.some((key) => !(key in source))
  ) throw new ScriptDraftHandoffContractError();
  const taskId = scriptDraftHandoffPositiveInteger(expected.taskId);
  const packageId = scriptDraftHandoffPositiveInteger(expected.packageId);
  const packageVersion = scriptDraftHandoffPositiveInteger(expected.packageVersion);
  const topicId = scriptDraftHandoffPositiveInteger(expected.topicId);
  const matrixIdentityVersionId = scriptDraftHandoffPositiveInteger(expected.matrixIdentityVersionId);
  const draftReady = source.handoff_state === "script_draft_ready"
    && source.script_status === "draft"
    && source.requires_script_plan === true;
  const confirmedReady = source.handoff_state === "script_confirmed_ready"
    && source.script_status === "confirmed"
    && source.requires_script_plan === false;
  if (
    (!draftReady && !confirmedReady)
    || source.persisted !== true
    || source.video_task_created !== false
    || source.queued !== false
    || source.generated !== false
    || scriptDraftHandoffPositiveInteger(source.package_id) !== packageId
    || scriptDraftHandoffPositiveInteger(source.package_version) !== packageVersion
    || scriptDraftHandoffPositiveInteger(source.task_id) !== taskId
    || scriptDraftHandoffPositiveInteger(source.topic_id) !== topicId
    || scriptDraftHandoffPositiveInteger(source.matrix_identity_version_id) !== matrixIdentityVersionId
    || scriptDraftHandoffPositiveInteger(source.script_id) < 1
  ) throw new ScriptDraftHandoffContractError();
  return source as unknown as MarketingContentScriptDraftHandoffResponse;
}

export function scriptDraftHandoffFailureStatus(
  status: number | undefined,
): ScriptDraftHandoffFailureStatus {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
}

export type ContentRevisionType =
  | "condense"
  | "stronger_hook"
  | "audience_resonance"
  | "refresh";

export interface MarketingContentRevisionPreflightRequest {
  revision_type: ContentRevisionType;
  instruction: string;
}

export interface MarketingContentRevisionExecuteRequest {
  revision_type: ContentRevisionType;
  instruction: string;
  expected_parent_version: number;
}

export interface RevisionExecutionExpectation {
  taskId: number;
  parentPackageId: number;
  parentVersion: number;
  targetId: number;
  targetOrdinal: number;
  matrixIdentityVersionId: number;
  playbookVersionId: number;
  revisionType: ContentRevisionType;
}

export type RevisionExecutionFailureStatus =
  | "forbidden"
  | "not_found"
  | "conflict"
  | "invalid"
  | "weak"
  | "failed";

export class RevisionExecutionContractError extends Error {
  constructor() {
    super("Revision execution response is invalid");
    this.name = "RevisionExecutionContractError";
  }
}

export function validateRevisionExecutionDetail(
  detail: MarketingContentPackageDetail,
  expected: RevisionExecutionExpectation,
): MarketingContentPackageDetail {
  if (
    detail.task_id !== expected.taskId
    || detail.parent_package_id !== expected.parentPackageId
    || detail.version !== expected.parentVersion + 1
    || detail.target_id !== expected.targetId
    || detail.target_ordinal !== expected.targetOrdinal
    || detail.matrix_identity_version_id !== expected.matrixIdentityVersionId
    || detail.identity.matrix_identity_version_id !== expected.matrixIdentityVersionId
    || detail.playbook_version_id !== expected.playbookVersionId
    || detail.generation_type !== "rewrite"
    || detail.rewrite_type !== expected.revisionType
    || detail.status !== "ready_for_review"
    || detail.confirmed_at !== null
    || detail.citation_state !== "loaded"
    || detail.actual_citation_count !== detail.citations.length
  ) throw new RevisionExecutionContractError();
  return detail;
}

export function revisionExecutionFailureStatus(
  status: number | undefined,
): RevisionExecutionFailureStatus {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
}

export interface MarketingContentRevisionPreflightResponse {
  validation_state: "preflight_passed";
  persisted: false;
  queued: false;
  generated: false;
  child_package_id: null;
  parent_package_id: number;
  task_id: number;
  matrix_identity_version_id: number;
  playbook_version_id: number;
  revision_type: ContentRevisionType;
  instruction: string;
  generation_type: "rewrite";
  proposed_status: "draft";
}

export interface RevisionPreflightExpectation {
  taskId: number;
  packageId: number;
  matrixIdentityVersionId: number;
  playbookVersionId: number;
  revisionType: ContentRevisionType;
  instruction: string;
}

export class RevisionPreflightContractError extends Error {
  constructor() {
    super("Revision preflight response is invalid");
    this.name = "RevisionPreflightContractError";
  }
}

const revisionTypes: ContentRevisionType[] = [
  "condense",
  "stronger_hook",
  "audience_resonance",
  "refresh",
];
const revisionPreflightResponseKeys = [
  "validation_state",
  "persisted",
  "queued",
  "generated",
  "child_package_id",
  "parent_package_id",
  "task_id",
  "matrix_identity_version_id",
  "playbook_version_id",
  "revision_type",
  "instruction",
  "generation_type",
  "proposed_status",
] as const;

function revisionPreflightPositiveInteger(value: unknown): number {
  if (!Number.isInteger(value) || typeof value !== "number" || value < 1) {
    throw new RevisionPreflightContractError();
  }
  return value;
}

export function parseRevisionPreflightResponse(
  value: unknown,
  expected: RevisionPreflightExpectation,
): MarketingContentRevisionPreflightResponse {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new RevisionPreflightContractError();
  }
  const source = value as Record<string, unknown>;
  if (
    Object.keys(source).length !== revisionPreflightResponseKeys.length
    || revisionPreflightResponseKeys.some((key) => !(key in source))
  ) {
    throw new RevisionPreflightContractError();
  }
  const taskId = revisionPreflightPositiveInteger(expected.taskId);
  const packageId = revisionPreflightPositiveInteger(expected.packageId);
  const matrixIdentityVersionId = revisionPreflightPositiveInteger(expected.matrixIdentityVersionId);
  const playbookVersionId = revisionPreflightPositiveInteger(expected.playbookVersionId);
  const instruction = typeof expected.instruction === "string" ? expected.instruction.trim() : "";
  if (
    !revisionTypes.includes(expected.revisionType)
    || !instruction
    || instruction.length > 1000
    || source.validation_state !== "preflight_passed"
    || source.persisted !== false
    || source.queued !== false
    || source.generated !== false
    || source.child_package_id !== null
    || source.parent_package_id !== packageId
    || source.task_id !== taskId
    || source.matrix_identity_version_id !== matrixIdentityVersionId
    || source.playbook_version_id !== playbookVersionId
    || source.revision_type !== expected.revisionType
    || source.instruction !== instruction
    || source.generation_type !== "rewrite"
    || source.proposed_status !== "draft"
  ) {
    throw new RevisionPreflightContractError();
  }
  return source as unknown as MarketingContentRevisionPreflightResponse;
}

export function revisionPreflightFailureStatus(
  status: number | undefined,
): "forbidden" | "not_found" | "conflict" | "invalid" | "weak" | "failed" {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
}

export interface ContentPlaybookCreateInput {
  name: string;
  description?: string;
  industry_key?: string;
  rules_json: Record<string, unknown>;
  change_summary?: string;
}

export interface ContentPlaybookVersionCreateInput {
  rules_json: Record<string, unknown>;
  change_summary: string;
}

export interface MatrixIdentityCreateInput {
  name: string;
  platform?: MatrixPlatform;
  social_account_id?: number | null;
  profile: MatrixIdentityProfile;
}

export type MatrixIdentityVersionCreateInput = Omit<MatrixIdentityCreateInput, "name">;

export interface XiantingEducationPresetCopyInput {
  name?: string;
}

export type MatrixResultGate = {
  status: "BLOCKED_BY_GATE";
  capability: "matrix_worker_results";
  reason: string;
};

export const MATRIX_RESULT_GATE: MatrixResultGate = {
  status: "BLOCKED_BY_GATE",
  capability: "matrix_worker_results",
  reason: "Worker结果、内容包与真实引用接口尚未开放，当前只接入任务创建、排队、详情与失败恢复。",
};
