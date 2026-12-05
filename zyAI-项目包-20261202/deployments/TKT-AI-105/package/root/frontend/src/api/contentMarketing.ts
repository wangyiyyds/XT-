import { api } from "./client";
import { parseRevisionPreflightResponse } from "../types/contentMarketing";
import type {
  ContentPlaybook,
  ContentPlaybookCreateInput,
  ContentPlaybookList,
  ContentPlaybookVersion,
  ContentPlaybookVersionCreateInput,
  DefinitionStatus,
  DailyContentTask,
  DailyTaskCreateInput,
  MatrixIdentity,
  MatrixIdentityCreateInput,
  MatrixIdentityList,
  MatrixIdentityVersion,
  MatrixIdentityVersionCreateInput,
  MarketingContentPackageDetail,
  MarketingContentPackageList,
  MarketingContentRevisionExecuteRequest,
  MarketingContentRevisionPreflightRequest,
  MarketingContentRevisionPreflightResponse,
  MarketingContentScriptDraftHandoffResponse,
  XiantingEducationPresetCopyInput,
} from "../types/contentMarketing";
import { parsePackageDetailResponse, parsePackageListResponse } from "../utils/packageRead";

const BASE_PATH = "/content-marketing";

export async function listContentPlaybooks(): Promise<ContentPlaybookList> {
  const response = await api.get<ContentPlaybookList>(`${BASE_PATH}/playbooks`);
  return response.data;
}

export async function getContentPlaybook(playbookId: number): Promise<ContentPlaybook> {
  const response = await api.get<ContentPlaybook>(`${BASE_PATH}/playbooks/${playbookId}`);
  return response.data;
}

export async function createContentPlaybook(
  input: ContentPlaybookCreateInput,
): Promise<ContentPlaybook> {
  const response = await api.post<ContentPlaybook>(`${BASE_PATH}/playbooks`, input);
  return response.data;
}

export async function copyXiantingEducationPreset(
  input: XiantingEducationPresetCopyInput = {},
): Promise<ContentPlaybook> {
  const response = await api.post<ContentPlaybook>(
    `${BASE_PATH}/playbooks/presets/xianting-education`,
    input,
  );
  return response.data;
}

export async function updateContentPlaybookStatus(
  playbookId: number,
  status: DefinitionStatus,
): Promise<ContentPlaybook> {
  const response = await api.patch<ContentPlaybook>(
    `${BASE_PATH}/playbooks/${playbookId}/status`,
    { status },
  );
  return response.data;
}

export async function listContentPlaybookVersions(
  playbookId: number,
): Promise<ContentPlaybookVersion[]> {
  const response = await api.get<ContentPlaybookVersion[]>(
    `${BASE_PATH}/playbooks/${playbookId}/versions`,
  );
  return response.data;
}

export async function getContentPlaybookVersion(
  playbookId: number,
  versionId: number,
): Promise<ContentPlaybookVersion> {
  const response = await api.get<ContentPlaybookVersion>(
    `${BASE_PATH}/playbooks/${playbookId}/versions/${versionId}`,
  );
  return response.data;
}

export async function createContentPlaybookVersion(
  playbookId: number,
  input: ContentPlaybookVersionCreateInput,
): Promise<ContentPlaybookVersion> {
  const response = await api.post<ContentPlaybookVersion>(
    `${BASE_PATH}/playbooks/${playbookId}/versions`,
    input,
  );
  return response.data;
}

export async function listMatrixIdentities(): Promise<MatrixIdentityList> {
  const response = await api.get<MatrixIdentityList>(`${BASE_PATH}/identities`);
  return response.data;
}

export async function getMatrixIdentity(identityId: number): Promise<MatrixIdentity> {
  const response = await api.get<MatrixIdentity>(`${BASE_PATH}/identities/${identityId}`);
  return response.data;
}

export async function createMatrixIdentity(
  input: MatrixIdentityCreateInput,
): Promise<MatrixIdentity> {
  const response = await api.post<MatrixIdentity>(`${BASE_PATH}/identities`, input);
  return response.data;
}

export async function updateMatrixIdentityStatus(
  identityId: number,
  status: DefinitionStatus,
): Promise<MatrixIdentity> {
  const response = await api.patch<MatrixIdentity>(
    `${BASE_PATH}/identities/${identityId}/status`,
    { status },
  );
  return response.data;
}

export async function listMatrixIdentityVersions(
  identityId: number,
): Promise<MatrixIdentityVersion[]> {
  const response = await api.get<MatrixIdentityVersion[]>(
    `${BASE_PATH}/identities/${identityId}/versions`,
  );
  return response.data;
}

export async function getMatrixIdentityVersion(
  identityId: number,
  versionId: number,
): Promise<MatrixIdentityVersion> {
  const response = await api.get<MatrixIdentityVersion>(
    `${BASE_PATH}/identities/${identityId}/versions/${versionId}`,
  );
  return response.data;
}

export async function createMatrixIdentityVersion(
  identityId: number,
  input: MatrixIdentityVersionCreateInput,
): Promise<MatrixIdentityVersion> {
  const response = await api.post<MatrixIdentityVersion>(
    `${BASE_PATH}/identities/${identityId}/versions`,
    input,
  );
  return response.data;
}

function idempotencyHeaders(idempotencyKey: string) {
  return { headers: { "Idempotency-Key": idempotencyKey } };
}

export async function createDailyContentTask(
  input: DailyTaskCreateInput,
  idempotencyKey: string,
): Promise<DailyContentTask> {
  const response = await api.post<DailyContentTask>(
    `${BASE_PATH}/tasks`,
    input,
    idempotencyHeaders(idempotencyKey),
  );
  return response.data;
}

export async function getDailyContentTask(taskId: number): Promise<DailyContentTask> {
  const response = await api.get<DailyContentTask>(`${BASE_PATH}/tasks/${taskId}`);
  return response.data;
}

export async function listDailyContentPackages(taskId: number): Promise<MarketingContentPackageList> {
  const response = await api.get<unknown>(`${BASE_PATH}/tasks/${taskId}/packages`);
  return parsePackageListResponse(response.data, taskId);
}

export async function getDailyContentPackage(
  taskId: number,
  packageId: number,
): Promise<MarketingContentPackageDetail> {
  const response = await api.get<unknown>(`${BASE_PATH}/tasks/${taskId}/packages/${packageId}`);
  return parsePackageDetailResponse(response.data, taskId, packageId);
}

export async function confirmDailyContentPackage(
  taskId: number,
  packageId: number,
): Promise<MarketingContentPackageDetail> {
  const response = await api.post<unknown>(
    `${BASE_PATH}/tasks/${taskId}/packages/${packageId}/confirm`,
    {},
  );
  const detail = parsePackageDetailResponse(response.data, taskId, packageId);
  if (detail.status !== "confirmed" || !detail.confirmed_at) {
    throw new Error("Package confirmation response is invalid");
  }
  return detail;
}

export async function createDailyContentScriptDraftHandoff(
  taskId: number,
  packageDetail: MarketingContentPackageDetail,
  topicId: number,
  idempotencyKey: string,
): Promise<MarketingContentScriptDraftHandoffResponse> {
  if (!idempotencyKey) throw new Error("Script draft handoff request is invalid");
  const response = await api.post<unknown>(
    `${BASE_PATH}/tasks/${taskId}/packages/${packageDetail.id}/script-draft-handoff`,
    {},
    idempotencyHeaders(idempotencyKey),
  );
  const { parseScriptDraftHandoffResponse } = await import("../types/contentMarketing");
  return parseScriptDraftHandoffResponse(response.data, {
    taskId,
    packageId: packageDetail.id,
    packageVersion: packageDetail.version,
    topicId,
    matrixIdentityVersionId: packageDetail.matrix_identity_version_id,
  });
}

export async function preflightDailyContentRevision(
  taskId: number,
  packageId: number,
  matrixIdentityVersionId: number,
  playbookVersionId: number,
  input: MarketingContentRevisionPreflightRequest,
): Promise<MarketingContentRevisionPreflightResponse> {
  const response = await api.post<unknown>(
    `${BASE_PATH}/tasks/${taskId}/packages/${packageId}/revision-preflight`,
    input,
  );
  return parseRevisionPreflightResponse(response.data, {
    taskId,
    packageId,
    matrixIdentityVersionId,
    playbookVersionId,
    revisionType: input.revision_type,
    instruction: input.instruction,
  });
}

export async function executeDailyContentRevision(
  taskId: number,
  parent: MarketingContentPackageDetail,
  input: MarketingContentRevisionExecuteRequest,
  idempotencyKey: string,
): Promise<MarketingContentPackageDetail> {
  if (!idempotencyKey) throw new Error("Revision execution request is invalid");
  const response = await api.post<unknown>(
    `${BASE_PATH}/tasks/${taskId}/packages/${parent.id}/revisions`,
    {
      revision_type: input.revision_type,
      instruction: input.instruction,
      expected_parent_version: input.expected_parent_version,
    },
    idempotencyHeaders(idempotencyKey),
  );
  const source = response.data as { id?: unknown } | null;
  if (!source || !Number.isInteger(source.id) || typeof source.id !== "number" || source.id < 1) {
    throw new Error("Revision execution response is invalid");
  }
  return parsePackageDetailResponse(response.data, taskId, source.id);
}

export async function queueDailyContentTask(
  taskId: number,
  idempotencyKey: string,
): Promise<DailyContentTask> {
  const response = await api.post<DailyContentTask>(
    `${BASE_PATH}/tasks/${taskId}/queue`,
    null,
    idempotencyHeaders(idempotencyKey),
  );
  return response.data;
}

export async function retryDailyContentTask(
  taskId: number,
  idempotencyKey: string,
): Promise<DailyContentTask> {
  const response = await api.post<DailyContentTask>(
    `${BASE_PATH}/tasks/${taskId}/retry`,
    null,
    idempotencyHeaders(idempotencyKey),
  );
  return response.data;
}
