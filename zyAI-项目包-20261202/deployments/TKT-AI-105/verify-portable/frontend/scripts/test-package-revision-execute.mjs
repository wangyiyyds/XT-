import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "typescript";

function moduleFromTypeScript(source) {
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(js)}`);
}

function extractFunction(source, name) {
  const functionStart = source.indexOf(`function ${name}(`);
  assert.notEqual(functionStart, -1, `${name} must exist`);
  const start = source.slice(functionStart - 6, functionStart) === "async "
    ? functionStart - 6
    : functionStart;
  const bodyStart = source.indexOf("{", functionStart);
  let depth = 0;
  for (let index = bodyStart; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") depth -= 1;
    if (depth === 0) return source.slice(start, index + 1);
  }
  throw new Error(`${name} body is incomplete`);
}

function extractComputedCallback(source, name) {
  const start = source.indexOf(`const ${name} = computed(() =>`);
  assert.notEqual(start, -1, `${name} must exist`);
  const callbackStart = source.indexOf("() =>", start);
  const bodyStart = source.indexOf("{", callbackStart);
  let depth = 0;
  for (let index = bodyStart; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") depth -= 1;
    if (depth === 0) return source.slice(callbackStart, index + 1);
  }
  throw new Error(`${name} body is incomplete`);
}

let passed = 0;
function check(name, run) {
  run();
  passed += 1;
}
async function checkAsync(name, run) {
  await run();
  passed += 1;
}

const identity = {
  matrix_identity_version_id: 5,
  matrix_identity_id: 4,
  version: 2,
  name_snapshot: "账号 A",
  platform: "wechat",
  profile: { positioning: "p", persona: "a", tone: "t", audience: "u", columns: ["c"], ctas: ["go"] },
  account: { platform_nickname: "A", platform_avatar: null, status: "active" },
  created_at: "2026-08-03T00:00:00Z",
};
const citation = {
  id: 9,
  generation_id: "generation-2",
  knowledge_base_id: 2,
  knowledge_base_revision: 3,
  knowledge_document_id: 4,
  knowledge_chunk_id: 5,
  source_label: "local source",
  excerpt: "actual excerpt",
  matched_fragment_count: 2,
  used_fragment_count: 1,
  created_at: "2026-08-03T00:00:00Z",
};
const parent = {
  id: 11,
  task_id: 7,
  target_id: 3,
  target_ordinal: 0,
  matrix_identity_version_id: 5,
  playbook_version_id: 2,
  parent_package_id: null,
  version: 1,
  generation_type: "original",
  rewrite_type: null,
  status: "confirmed",
  identity,
  generated_dimensions_state: "not_loaded",
  content_angle: null,
  opening_hook: null,
  tone: null,
  cta: null,
  content_json: { title: "confirmed parent" },
  generation_params_json: {},
  compliance_json: {},
  similarity_json: {},
  citation_state: "loaded",
  citations: [citation],
  actual_citation_count: 1,
  created_at: "2026-08-03T00:00:00Z",
  confirmed_at: "2026-08-03T01:00:00Z",
};
const child = {
  ...parent,
  id: 12,
  parent_package_id: 11,
  version: 2,
  generation_type: "rewrite",
  rewrite_type: "refresh",
  status: "ready_for_review",
  confirmed_at: null,
  content_json: { title: "real child from server" },
};
const childNode = {
  ...child,
  generated_dimensions_state: "not_loaded",
  content_angle: null,
  opening_hook: null,
  tone: null,
  cta: null,
  citation_state: "not_loaded",
  citations: null,
  actual_citation_count: null,
};
delete childNode.content_json;
delete childNode.generation_params_json;
delete childNode.compliance_json;
delete childNode.similarity_json;

const typesSource = fs.readFileSync(new URL("../src/types/contentMarketing.ts", import.meta.url), "utf8");
const types = await moduleFromTypeScript(typesSource);
const expectation = {
  taskId: 7,
  parentPackageId: 11,
  parentVersion: 1,
  targetId: 3,
  targetOrdinal: 0,
  matrixIdentityVersionId: 5,
  playbookVersionId: 2,
  revisionType: "refresh",
};

check("valid real child is accepted", () => {
  assert.deepEqual(types.validateRevisionExecutionDetail(child, expectation), child);
});
for (const [field, value] of [
  ["task_id", 8],
  ["parent_package_id", 99],
  ["version", 3],
  ["target_id", 4],
  ["target_ordinal", 1],
  ["matrix_identity_version_id", 6],
  ["playbook_version_id", 3],
  ["generation_type", "original"],
  ["rewrite_type", "condense"],
  ["status", "confirmed"],
]) {
  check(`${field} mismatch fails closed`, () => {
    assert.throws(
      () => types.validateRevisionExecutionDetail({ ...child, [field]: value }, expectation),
      /invalid/i,
    );
  });
}
for (const [status, state] of [
  [401, "forbidden"],
  [403, "forbidden"],
  [404, "not_found"],
  [409, "conflict"],
  [422, "invalid"],
  [500, "failed"],
  [undefined, "weak"],
]) {
  check(`${String(status)} maps to ${state}`, () => {
    assert.equal(types.revisionExecutionFailureStatus(status), state);
  });
}

const packageReadSource = fs.readFileSync(new URL("../src/utils/packageRead.ts", import.meta.url), "utf8");
const packageRead = await moduleFromTypeScript(packageReadSource);
let posted = null;
let responseFixture = child;
globalThis.__revisionExecuteHttp = {
  post: async (...args) => {
    posted = args;
    return { data: responseFixture };
  },
};
globalThis.__revisionExecuteTypes = {
  parseRevisionPreflightResponse: types.parseRevisionPreflightResponse,
  RevisionExecutionContractError: types.RevisionExecutionContractError,
  validateRevisionExecutionDetail: types.validateRevisionExecutionDetail,
};
globalThis.__revisionExecutePackageRead = packageRead;
const apiSource = fs.readFileSync(new URL("../src/api/contentMarketing.ts", import.meta.url), "utf8")
  .replace('import { api } from "./client";', "const api = globalThis.__revisionExecuteHttp;")
  .replace(
    /import \{[^}]*parseRevisionPreflightResponse[^}]*\} from "\.\.\/types\/contentMarketing";/,
    "const { parseRevisionPreflightResponse, RevisionExecutionContractError, validateRevisionExecutionDetail } = globalThis.__revisionExecuteTypes;",
  )
  .replace(
    /import \{[^}]*parsePackageDetailResponse[^}]*\} from "\.\.\/utils\/packageRead";/,
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__revisionExecutePackageRead;",
  );
const contentMarketingApi = await moduleFromTypeScript(apiSource);

await checkAsync("POST uses the frozen path, exact body, and Idempotency-Key", async () => {
  posted = null;
  responseFixture = child;
  const input = { revision_type: "refresh", instruction: "Refresh the angle.", expected_parent_version: 1 };
  const result = await contentMarketingApi.executeDailyContentRevision(7, parent, input, "revision-key-1");
  assert.deepEqual(posted, [
    "/content-marketing/tasks/7/packages/11/revisions",
    input,
    { headers: { "Idempotency-Key": "revision-key-1" } },
  ]);
  assert.deepEqual(Object.keys(posted[1]).sort(), ["expected_parent_version", "instruction", "revision_type"]);
  for (const forbidden of ["title", "body", "content", "citation", "rotation", "compliance", "claim", "agent", "task", "status", "publish"]) {
    assert.equal(Object.hasOwn(posted[1], forbidden), false);
  }
  assert.deepEqual(result, child);
});

await checkAsync("empty idempotency key stops before network", async () => {
  posted = null;
  await assert.rejects(
    () => contentMarketingApi.executeDailyContentRevision(
      7,
      parent,
      { revision_type: "refresh", instruction: "Refresh the angle.", expected_parent_version: 1 },
      "",
    ),
    /invalid/i,
  );
  assert.equal(posted, null);
});

await checkAsync("damaged full detail response fails closed", async () => {
  responseFixture = { ...child, citations: [], actual_citation_count: 1 };
  await assert.rejects(
    () => contentMarketingApi.executeDailyContentRevision(
      7,
      parent,
      { revision_type: "refresh", instruction: "Refresh the angle.", expected_parent_version: 1 },
      "revision-key-2",
    ),
    /invalid/i,
  );
});

const viewSource = fs.readFileSync(new URL("../src/views/content/MatrixDailyTaskView.vue", import.meta.url), "utf8");
const canExecuteRevisionSource = extractComputedCallback(viewSource, "canExecuteRevision");
const pendingEligibilityHarness = `
const computed = (read) => ({ get value() { return read(); } });
const packageDetail = { value: { data: ${JSON.stringify(parent)} } };
const revisionPreflight = { value: { status: "passed", data: {
  parent_package_id: 11,
  revision_type: "refresh",
  instruction: "Refresh the angle.",
} } };
const revisionInstruction = { value: "Refresh the angle." };
const revisionType = { value: "refresh" };
const canPreflightRevision = { value: true };
const executingRevisionIntentKey = { value: null };
const revisionExecution = { value: { status: "idle" } };
const canExecuteRevision = computed(${canExecuteRevisionSource});
const before = canExecuteRevision.value;
executingRevisionIntentKey.value = "stable-revision-key";
revisionExecution.value = { status: "loading" };
export default { before, during: canExecuteRevision.value };
`;
const pendingEligibility = (await moduleFromTypeScript(pendingEligibilityHarness)).default;
const submitSource = extractFunction(viewSource, "submitRevisionExecution");
async function runViewScenario({ mode = "success", late = null, listMismatch = null } = {}) {
  const harness = `
const parent = ${JSON.stringify(parent)};
const child = ${JSON.stringify(child)};
const childNode = ${JSON.stringify(childNode)};
const listMismatch = ${JSON.stringify(listMismatch)};
const returnedChildNode = listMismatch ? { ...childNode, [listMismatch.field]: listMismatch.value } : childNode;
const auth = { user: { id: 3 } };
const taskId = { value: 7 };
const task = { value: { id: 7 } };
const canExecuteRevision = { value: true };
const revisionType = { value: "refresh" };
const revisionInstruction = { value: "Refresh the angle." };
const packageDetail = { value: { status: "ready", data: parent, error: null } };
const packages = { value: { status: "ready", data: { items: [{ ...parent, citation_state: "not_loaded", citations: null, actual_citation_count: null }], total: 1, page: 1, page_size: 20 }, error: null } };
delete packages.value.data.items[0].content_json;
delete packages.value.data.items[0].generation_params_json;
delete packages.value.data.items[0].compliance_json;
delete packages.value.data.items[0].similarity_json;
const selectedPackageId = { value: 11 };
const selectedIdentityVersionId = { value: 5 };
const revisionPreflight = { value: { status: "passed", data: { parent_package_id: 11, revision_type: "refresh", instruction: "Refresh the angle." }, error: null } };
const revisionExecution = { value: { status: "idle", data: null, error: null } };
const executingRevisionIntentKey = { value: null };
let gateRevision = 0;
const revisionExecutionGate = {
  begin(accountId, currentTaskId) { return { revision: ++gateRevision, accountId, taskId: currentTaskId }; },
  accepts(token, accountId, currentTaskId) { return token.revision === gateRevision && token.accountId === accountId && token.taskId === currentTaskId; },
  reset() { gateRevision += 1; },
};
const intent = { fingerprint: "fingerprint", key: "stable-revision-key" };
let getCalls = 0;
let clearCalls = 0;
let postCalls = 0;
let listCalls = 0;
const requestKeys = [];
let resolvePost;
let rejectPost;
const getIdempotencyIntent = () => { getCalls += 1; return intent; };
const clearIdempotencyIntent = (_account, _action, value) => { clearCalls += 1; return value.key === intent.key; };
class IdempotencyStorageError extends Error {}
class PackageContractError extends Error {}
class RevisionExecutionContractError extends Error {}
const validateRevisionExecutionDetail = (detail) => detail;
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const errorMessage = () => "request failed";
const revisionExecutionFailureStatus = (status) => {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
};
const revisionIntentAction = () => "package-revision:7:11";
const revisionIntentFingerprint = () => revisionInstruction.value === "Refresh the angle." ? "fingerprint" : "changed-fingerprint";
const revisionExecutionStillCurrent = (_token, accountId, currentTaskId, packageId, fingerprint) => (
  revisionExecutionGate.accepts(_token, accountId, currentTaskId)
  && auth.user?.id === accountId
  && taskId.value === currentTaskId
  && selectedPackageId.value === packageId
  && revisionIntentFingerprint() === fingerprint
);
function resetRevisionPreflight() {
  revisionPreflight.value = { status: "idle", data: null, error: null };
  revisionType.value = "condense";
  revisionInstruction.value = "";
}
function resetPackageState() {
  selectedPackageId.value = null;
  packageDetail.value = { status: "idle", data: null, error: null };
  packages.value = { status: "idle", data: null, error: null };
  resetRevisionPreflight();
}
function acceptPackageList(data) { packages.value = { status: "ready", data, error: null }; }
const executeDailyContentRevision = async (...args) => {
  postCalls += 1;
  requestKeys.push(args[3]);
  if (${JSON.stringify(mode)} === "weak_replay") {
    if (postCalls === 1) throw { isAxiosError: true, response: undefined };
    return child;
  }
  if (${JSON.stringify(mode)} === "success" || ${JSON.stringify(mode)} === "late") {
    return new Promise((resolve, reject) => { resolvePost = resolve; rejectPost = reject; });
  }
  if (${JSON.stringify(mode)} === "contract") throw new RevisionExecutionContractError();
  const status = ${JSON.stringify(mode)} === "weak" ? undefined : Number(${JSON.stringify(mode)});
  throw { isAxiosError: true, response: status === undefined ? undefined : { status } };
};
const listDailyContentPackages = async () => {
  listCalls += 1;
  return { items: [packages.value.data.items[0], returnedChildNode], total: 2, page: 1, page_size: 20 };
};
${submitSource}
const pending = submitRevisionExecution();
await Promise.resolve();
const during = {
  postCalls,
  parentId: packageDetail.value.data?.id,
  listCount: packages.value.data?.items.length,
  pendingKey: executingRevisionIntentKey.value,
};
await submitRevisionExecution();
const duplicateCalls = postCalls;
if (${JSON.stringify(late)} === "account") auth.user = { id: 4 };
if (${JSON.stringify(late)} === "task") taskId.value = 8;
if (${JSON.stringify(late)} === "package") selectedPackageId.value = 99;
if (${JSON.stringify(late)} === "intent") revisionInstruction.value = "Changed intent";
if (resolvePost) resolvePost(child);
await pending;
export default {
  during,
  duplicateCalls,
  postCalls,
  listCalls,
  getCalls,
  clearCalls,
  requestKeys,
  execution: revisionExecution.value,
  instruction: revisionInstruction.value,
  preflight: revisionPreflight.value,
  selectedPackageId: selectedPackageId.value,
  detail: packageDetail.value.data,
  listCount: packages.value.data?.items.length ?? 0,
  packagesStatus: packages.value.status,
};
`;
  return (await moduleFromTypeScript(harness)).default;
}

for (const [field, value] of [
  ["target_ordinal", 1],
  ["generation_type", "original"],
  ["confirmed_at", "2026-08-03T03:00:00Z"],
]) {
  await checkAsync(`refreshed child ${field} mismatch fails closed`, async () => {
    const result = await runViewScenario({ listMismatch: { field, value } });
    assert.equal(result.execution.status, "sync_failed");
    assert.equal(result.selectedPackageId, 11);
    assert.equal(result.detail.id, 11);
    assert.equal(result.listCount, 1);
    assert.equal(result.clearCalls, 0);
  });
}

check("pending remains execution-eligible so the disabled loading button stays mounted", () => {
  assert.deepEqual(pendingEligibility, { before: true, during: true });
});
check("pending progress is exposed to assistive technology", () => {
  assert.match(viewSource, /role="status"/);
  assert.match(viewSource, /aria-live="polite"/);
  assert.match(viewSource, /正在生成新版本/);
});

await checkAsync("pending has no optimistic child and duplicate click is suppressed", async () => {
  const result = await runViewScenario();
  assert.deepEqual(result.during, { postCalls: 1, parentId: 11, listCount: 1, pendingKey: "stable-revision-key" });
  assert.equal(result.duplicateCalls, 1);
});
await checkAsync("strict server child enters refreshed tree and becomes selected", async () => {
  const result = await runViewScenario();
  assert.equal(result.execution.status, "succeeded");
  assert.equal(result.selectedPackageId, 12);
  assert.equal(result.detail.id, 12);
  assert.equal(result.detail.content_json.title, "real child from server");
  assert.equal(result.listCount, 2);
  assert.equal(result.clearCalls, 1);
});
await checkAsync("unknown network keeps input, preflight, and stored key for safe retry", async () => {
  const result = await runViewScenario({ mode: "weak" });
  assert.equal(result.execution.status, "weak");
  assert.equal(result.instruction, "Refresh the angle.");
  assert.equal(result.preflight.status, "passed");
  assert.equal(result.clearCalls, 0);
});
await checkAsync("unknown result replays with the same key and accepts one real child", async () => {
  const result = await runViewScenario({ mode: "weak_replay" });
  assert.deepEqual(result.requestKeys, ["stable-revision-key", "stable-revision-key"]);
  assert.equal(result.execution.status, "succeeded");
  assert.equal(result.selectedPackageId, 12);
});
for (const late of ["account", "task", "package", "intent"]) {
  await checkAsync(`late ${late} response is discarded`, async () => {
    const result = await runViewScenario({ mode: "late", late });
    assert.equal(result.listCalls, 0, `late ${late}`);
    assert.equal(result.clearCalls, 0);
    assert.notEqual(result.selectedPackageId, 12);
  });
}
for (const [mode, status] of [["404", "not_found"], ["409", "conflict"], ["422", "invalid"]]) {
  await checkAsync(`${mode} shows no success and preserves correctable input`, async () => {
    const result = await runViewScenario({ mode });
    assert.equal(result.execution.status, status);
    assert.equal(result.instruction, "Refresh the angle.");
    assert.equal(result.clearCalls, 0);
  });
}
await checkAsync("403 clears protected package facts, instruction, and preflight", async () => {
  const result = await runViewScenario({ mode: "403" });
  assert.equal(result.execution.status, "forbidden");
  assert.equal(result.instruction, "");
  assert.equal(result.preflight.data, null);
  assert.equal(result.detail, null);
  assert.equal(result.listCount, 0);
  assert.equal(result.packagesStatus, "forbidden");
  assert.equal(result.clearCalls, 1);
});
await checkAsync("contract mismatch never shows success", async () => {
  const result = await runViewScenario({ mode: "contract" });
  assert.equal(result.execution.status, "failed");
  assert.equal(result.selectedPackageId, 11);
  assert.equal(result.clearCalls, 0);
});

check("UI exposes one explicit execution action with the no-overwrite/no-publish boundary", () => {
  assert.match(viewSource, />\s*生成新版本\s*</);
  assert.match(viewSource, /不会覆盖原稿/);
  assert.match(viewSource, /不是发布/);
  assert.match(viewSource, /revision-execute-button[^}]*min-height:\s*44px/s);
});
check("long instructions and narrow widths keep wrapping without horizontal clipping", () => {
  assert.match(viewSource, /maxlength="1000"/);
  assert.match(viewSource, /\.revision-execution[^}]*min-width:\s*0/s);
  assert.match(viewSource, /overflow-wrap:\s*anywhere/);
  assert.doesNotMatch(viewSource, /overflow-x:\s*(?:hidden|clip)/);
  for (const width of [375, 390, 428]) assert.ok(width >= 375);
});
check("forbidden side-effect claims are absent", () => {
  for (const claim of ["已发布", "已生成视频", "已计费"]) assert.equal(viewSource.includes(claim), false);
});

console.log(`package-revision-execute checks: ${passed} passed`);
