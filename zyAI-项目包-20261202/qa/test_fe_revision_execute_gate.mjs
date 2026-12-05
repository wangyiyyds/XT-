import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "../frontend/node_modules/typescript/lib/typescript.js";

function importTypeScript(source, tag) {
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(js)}#${tag}`);
}

function extractFunction(source, name) {
  const marker = `function ${name}(`;
  const markerStart = source.indexOf(marker);
  assert.notEqual(markerStart, -1, `${name} must exist`);
  const start = source.slice(markerStart - 6, markerStart) === "async "
    ? markerStart - 6
    : markerStart;
  const bodyStart = source.indexOf("{", markerStart);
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
  process.stdout.write(`PASS ${name}\n`);
}
async function checkAsync(name, run) {
  await run();
  passed += 1;
  process.stdout.write(`PASS ${name}\n`);
}

const identity = {
  matrix_identity_version_id: 5,
  matrix_identity_id: 4,
  version: 2,
  name_snapshot: "代理 A",
  platform: "wechat",
  profile: {
    positioning: "positioning",
    persona: "persona",
    tone: "tone",
    audience: "audience",
    columns: ["column"],
    ctas: ["cta"],
  },
  account: { platform_nickname: "A", platform_avatar: null, status: "active" },
  created_at: "2026-08-03T00:00:00Z",
};
const citation = {
  id: 9,
  generation_id: "generation-child",
  knowledge_base_id: 2,
  knowledge_base_revision: 3,
  knowledge_document_id: 4,
  knowledge_chunk_id: 5,
  source_label: "真实本地引用",
  excerpt: "引用片段",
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
  content_json: { title: "已确认父包" },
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
  content_json: { title: "服务端真实子包" },
  citations: [{ ...citation, id: 10 }],
  confirmed_at: null,
};

function asNode(detail) {
  const node = {
    ...detail,
    generated_dimensions_state: "not_loaded",
    content_angle: null,
    opening_hook: null,
    tone: null,
    cta: null,
    citation_state: "not_loaded",
    citations: null,
    actual_citation_count: null,
  };
  delete node.content_json;
  delete node.generation_params_json;
  delete node.compliance_json;
  delete node.similarity_json;
  return node;
}

const parentNode = asNode(parent);
const childNode = asNode(child);
const typesSource = fs.readFileSync(
  new URL("../frontend/src/types/contentMarketing.ts", import.meta.url),
  "utf8",
);
const types = await importTypeScript(typesSource, "types");
const packageReadSource = fs.readFileSync(
  new URL("../frontend/src/utils/packageRead.ts", import.meta.url),
  "utf8",
);
const packageRead = await importTypeScript(packageReadSource, "package-read");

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

check("完整服务端子包契约通过", () => {
  assert.deepEqual(types.validateRevisionExecutionDetail(child, expectation), child);
});

for (const [name, damaged] of [
  ["task", { ...child, task_id: 8 }],
  ["parent", { ...child, parent_package_id: 99 }],
  ["version", { ...child, version: 3 }],
  ["target", { ...child, target_id: 4 }],
  ["target ordinal", { ...child, target_ordinal: 1 }],
  ["identity", { ...child, matrix_identity_version_id: 6 }],
  ["identity snapshot", { ...child, identity: { ...identity, matrix_identity_version_id: 6 } }],
  ["playbook", { ...child, playbook_version_id: 3 }],
  ["generation", { ...child, generation_type: "original" }],
  ["rewrite", { ...child, rewrite_type: "condense" }],
  ["status", { ...child, status: "confirmed" }],
  ["confirmed_at", { ...child, confirmed_at: "2026-08-03T02:00:00Z" }],
  ["citation state", { ...child, citation_state: "not_loaded" }],
  ["citation count", { ...child, actual_citation_count: 2 }],
]) {
  check(`完整详情 ${name} 错配 fail-closed`, () => {
    assert.throws(() => types.validateRevisionExecutionDetail(damaged, expectation), /invalid/i);
  });
}

for (const [status, expected] of [
  [401, "forbidden"],
  [403, "forbidden"],
  [404, "not_found"],
  [409, "conflict"],
  [422, "invalid"],
  [500, "failed"],
  [undefined, "weak"],
]) {
  check(`HTTP ${String(status)} 映射 ${expected}`, () => {
    assert.equal(types.revisionExecutionFailureStatus(status), expected);
  });
}

let postArgs = null;
let responseFixture = child;
globalThis.__qaRevisionHttp = {
  post: async (...args) => {
    postArgs = args;
    return { data: responseFixture };
  },
};
globalThis.__qaRevisionTypes = { parseRevisionPreflightResponse: types.parseRevisionPreflightResponse };
globalThis.__qaRevisionPackageRead = packageRead;
const apiSource = fs.readFileSync(
  new URL("../frontend/src/api/contentMarketing.ts", import.meta.url),
  "utf8",
)
  .replace('import { api } from "./client";', "const api = globalThis.__qaRevisionHttp;")
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__qaRevisionTypes;",
  )
  .replace(
    /import \{[^}]*parsePackageDetailResponse[^}]*\} from "\.\.\/utils\/packageRead";/,
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__qaRevisionPackageRead;",
  );
const apiModule = await importTypeScript(apiSource, "api");

await checkAsync("POST 仅三字段与 Idempotency-Key", async () => {
  postArgs = null;
  responseFixture = child;
  const input = {
    revision_type: "refresh",
    instruction: "请根据新证据刷新角度",
    expected_parent_version: 1,
    agent_id: 999,
    content_json: { forged: true },
    citations: [citation],
    publish: true,
  };
  const result = await apiModule.executeDailyContentRevision(7, parent, input, "revision-key-A");
  assert.deepEqual(postArgs, [
    "/content-marketing/tasks/7/packages/11/revisions",
    {
      revision_type: "refresh",
      instruction: "请根据新证据刷新角度",
      expected_parent_version: 1,
    },
    { headers: { "Idempotency-Key": "revision-key-A" } },
  ]);
  assert.deepEqual(result, child);
});

await checkAsync("空请求键在网络前拒绝", async () => {
  postArgs = null;
  await assert.rejects(
    () => apiModule.executeDailyContentRevision(
      7,
      parent,
      { revision_type: "refresh", instruction: "刷新", expected_parent_version: 1 },
      "",
    ),
    /invalid/i,
  );
  assert.equal(postArgs, null);
});

await checkAsync("API损坏详情不返回给页面", async () => {
  responseFixture = { ...child, citations: [], actual_citation_count: 1 };
  await assert.rejects(
    () => apiModule.executeDailyContentRevision(
      7,
      parent,
      { revision_type: "refresh", instruction: "刷新", expected_parent_version: 1 },
      "revision-key-B",
    ),
    /invalid/i,
  );
});

const memory = new Map();
globalThis.sessionStorage = {
  getItem: (key) => memory.has(key) ? memory.get(key) : null,
  setItem: (key, value) => memory.set(key, value),
  removeItem: (key) => memory.delete(key),
};
const intentSource = fs.readFileSync(
  new URL("../frontend/src/utils/idempotencyIntent.ts", import.meta.url),
  "utf8",
);
const intentModule = await importTypeScript(intentSource, "intent");
let uuid = 0;
const intentStore = intentModule.createIdempotencyIntentStore(
  globalThis.sessionStorage,
  () => `uuid-${++uuid}`,
);
check("同账号同意图稳定重放、异意图换键", () => {
  const first = intentStore.get(3, "package-revision:7:11", "fingerprint-a");
  const replay = intentStore.get(3, "package-revision:7:11", "fingerprint-a");
  const changed = intentStore.get(3, "package-revision:7:11", "fingerprint-b");
  assert.deepEqual(replay, first);
  assert.notEqual(changed.key, first.key);
});
check("A/B账号请求键隔离", () => {
  const accountA = intentStore.get(3, "package-revision:7:11", "fingerprint-c");
  const accountB = intentStore.get(4, "package-revision:7:11", "fingerprint-c");
  assert.notEqual(accountA.key, accountB.key);
  assert.equal(memory.size, 2);
});

const viewSource = fs.readFileSync(
  new URL("../frontend/src/views/content/MatrixDailyTaskView.vue", import.meta.url),
  "utf8",
);
const canExecuteRevisionSource = extractComputedCallback(viewSource, "canExecuteRevision");
const pendingEligibilityHarness = `
const computed = (read) => ({ get value() { return read(); } });
const packageDetail = { value: { data: ${JSON.stringify(parent)} } };
const revisionPreflight = { value: { status: "passed", data: {
  parent_package_id: 11,
  revision_type: "refresh",
  instruction: "请根据新证据刷新角度",
} } };
const revisionInstruction = { value: "请根据新证据刷新角度" };
const revisionType = { value: "refresh" };
const canPreflightRevision = { value: true };
const executingRevisionIntentKey = { value: null };
const revisionExecution = { value: { status: "idle" } };
const canExecuteRevision = computed(${canExecuteRevisionSource});
const before = canExecuteRevision.value;
executingRevisionIntentKey.value = "stable-key";
revisionExecution.value = { status: "loading" };
export default { before, during: canExecuteRevision.value };
`;
const pendingEligibility = (
  await importTypeScript(pendingEligibilityHarness, "pending-eligibility")
).default;
const actionSource = extractFunction(viewSource, "revisionIntentAction");
const fingerprintSource = extractFunction(viewSource, "revisionIntentFingerprint");
const submitSource = extractFunction(viewSource, "submitRevisionExecution");

async function runViewScenario({ mode = "success", late = null, listMutation = null } = {}) {
  const harness = `
const parent = ${JSON.stringify(parent)};
const child = ${JSON.stringify(child)};
const parentNode = ${JSON.stringify(parentNode)};
const baseChildNode = ${JSON.stringify(childNode)};
const auth = { user: { id: 3 } };
const taskId = { value: 7 };
const task = { value: { id: 7 } };
const canExecuteRevision = { value: true };
const revisionType = { value: "refresh" };
const revisionInstruction = { value: "请根据新证据刷新角度" };
const packageDetail = { value: { status: "ready", data: parent, error: null } };
const packages = { value: { status: "ready", data: { items: [parentNode], total: 1, page: 1, page_size: 20 }, error: null } };
const selectedPackageId = { value: 11 };
const selectedIdentityVersionId = { value: 5 };
const revisionPreflight = { value: { status: "passed", data: { parent_package_id: 11, revision_type: "refresh", instruction: "请根据新证据刷新角度" }, error: null } };
const revisionExecution = { value: { status: "idle", data: null, error: null } };
const executingRevisionIntentKey = { value: null };
let gateRevision = 0;
const revisionExecutionGate = {
  begin(accountId, currentTaskId) { return { revision: ++gateRevision, accountId, taskId: currentTaskId }; },
  accepts(token, accountId, currentTaskId) { return token.revision === gateRevision && token.accountId === accountId && token.taskId === currentTaskId; },
  reset() { gateRevision += 1; },
};
const intent = { fingerprint: "fingerprint", key: "stable-key" };
let postCalls = 0;
let listCalls = 0;
let clearCalls = 0;
const requestKeys = [];
let resolvePost;
const getIdempotencyIntent = () => intent;
const clearIdempotencyIntent = () => { clearCalls += 1; return true; };
class IdempotencyStorageError extends Error {}
const { PackageContractError, parsePackageListResponse } = globalThis.__qaRevisionPackageRead;
const { RevisionExecutionContractError, validateRevisionExecutionDetail, revisionExecutionFailureStatus } = globalThis.__qaRevisionTypesFull;
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const errorMessage = () => "请求失败";
${actionSource}
${fingerprintSource}
function revisionExecutionStillCurrent(token, accountId, currentTaskId, packageId, fingerprint) {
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
  if (${JSON.stringify(mode)} === "weak_replay" && postCalls === 1) {
    throw { isAxiosError: true, response: undefined };
  }
  if (${JSON.stringify(mode)} === "weak_replay") return child;
  if (${JSON.stringify(mode)} === "success" || ${JSON.stringify(mode)} === "late" || ${JSON.stringify(mode)} === "list_mismatch") {
    return new Promise((resolve) => { resolvePost = resolve; });
  }
  if (${JSON.stringify(mode)} === "detail_contract") return { ...child, parent_package_id: 99 };
  const status = ${JSON.stringify(mode)} === "weak" ? undefined : Number(${JSON.stringify(mode)});
  throw { isAxiosError: true, response: status === undefined ? undefined : { status } };
};
const listDailyContentPackages = async () => {
  listCalls += 1;
  const mutation = ${JSON.stringify(listMutation)};
  const listedChild = mutation ? { ...baseChildNode, [mutation.field]: mutation.value } : baseChildNode;
  return parsePackageListResponse({ items: [parentNode, listedChild], total: 2, page: 1, page_size: 20 }, 7);
};
${submitSource}
const first = submitRevisionExecution();
await Promise.resolve();
const pending = {
  postCalls,
  listCount: packages.value.data?.items?.length ?? 0,
  parentId: packageDetail.value.data?.id ?? null,
};
if (${JSON.stringify(mode)} !== "weak_replay") await submitRevisionExecution();
const duplicateCalls = postCalls;
if (${JSON.stringify(late)} === "account") auth.user = { id: 4 };
if (${JSON.stringify(late)} === "task") taskId.value = 8;
if (${JSON.stringify(late)} === "package") selectedPackageId.value = 99;
if (${JSON.stringify(late)} === "intent") revisionInstruction.value = "意图已变化";
if (resolvePost) resolvePost(child);
await first;
if (${JSON.stringify(mode)} === "weak_replay") await submitRevisionExecution();
export default {
  pending,
  duplicateCalls,
  postCalls,
  listCalls,
  clearCalls,
  requestKeys,
  status: revisionExecution.value.status,
  data: revisionExecution.value.data,
  selectedPackageId: selectedPackageId.value,
  detail: packageDetail.value.data,
  listCount: packages.value.data?.items?.length ?? 0,
  instruction: revisionInstruction.value,
  preflight: revisionPreflight.value,
  packagesStatus: packages.value.status,
};`;
  globalThis.__qaRevisionTypesFull = types;
  return (await importTypeScript(harness, `view-${mode}-${late}-${JSON.stringify(listMutation)}`)).default;
}

await checkAsync("pending不拼子包且重复点击仅一请求", async () => {
  const result = await runViewScenario();
  assert.deepEqual(result.pending, { postCalls: 1, listCount: 1, parentId: 11 });
  assert.equal(result.duplicateCalls, 1);
});
await checkAsync("成功后仅从刷新列表接纳真实子包并选中", async () => {
  const result = await runViewScenario();
  assert.equal(result.status, "succeeded");
  assert.equal(result.selectedPackageId, 12);
  assert.equal(result.detail.content_json.title, "服务端真实子包");
  assert.equal(result.listCount, 2);
  assert.equal(result.clearCalls, 1);
});
await checkAsync("未知结果同键重放后接纳一次真实子包", async () => {
  const result = await runViewScenario({ mode: "weak_replay" });
  assert.deepEqual(result.requestKeys, ["stable-key", "stable-key"]);
  assert.equal(result.status, "succeeded");
  assert.equal(result.selectedPackageId, 12);
});
await checkAsync("断网未知保留输入、预检与请求键", async () => {
  const result = await runViewScenario({ mode: "weak" });
  assert.equal(result.status, "weak");
  assert.equal(result.instruction, "请根据新证据刷新角度");
  assert.equal(result.preflight.status, "passed");
  assert.equal(result.clearCalls, 0);
});

for (const late of ["account", "task", "package", "intent"]) {
  await checkAsync(`迟到 ${late} 响应丢弃`, async () => {
    const result = await runViewScenario({ mode: "late", late });
    assert.equal(result.listCalls, 0);
    assert.equal(result.clearCalls, 0);
    assert.notEqual(result.selectedPackageId, 12);
  });
}

for (const [mode, status] of [["404", "not_found"], ["409", "conflict"], ["422", "invalid"], ["500", "failed"]]) {
  await checkAsync(`${mode} 不误报成功且保留可恢复输入`, async () => {
    const result = await runViewScenario({ mode });
    assert.equal(result.status, status);
    assert.equal(result.instruction, "请根据新证据刷新角度");
    assert.equal(result.clearCalls, 0);
    assert.equal(result.listCalls, 0);
  });
}
await checkAsync("401/403 清除授权事实和当前请求意图", async () => {
  for (const mode of ["401", "403"]) {
    const result = await runViewScenario({ mode });
    assert.equal(result.status, "forbidden");
    assert.equal(result.detail, null);
    assert.equal(result.listCount, 0);
    assert.equal(result.instruction, "");
    assert.equal(result.preflight.data, null);
    assert.equal(result.packagesStatus, "forbidden");
    assert.equal(result.clearCalls, 1);
  }
});
await checkAsync("完整详情错配0成功", async () => {
  const result = await runViewScenario({ mode: "detail_contract" });
  assert.equal(result.status, "failed");
  assert.equal(result.selectedPackageId, 11);
  assert.equal(result.listCalls, 0);
  assert.equal(result.clearCalls, 0);
});

const listContractLeaks = [];
for (const mutation of [
  { field: "target_ordinal", value: 1 },
  { field: "generation_type", value: "original" },
  { field: "confirmed_at", value: "2026-08-03T02:00:00Z" },
]) {
  const result = await runViewScenario({ mode: "list_mismatch", listMutation: mutation });
  if (result.status === "succeeded" || result.selectedPackageId === 12 || result.clearCalls !== 0) {
    listContractLeaks.push({ mutation, result });
    process.stdout.write(`FAIL 刷新列表 ${mutation.field} 错配仍被标记成功\n`);
  } else {
    passed += 1;
    process.stdout.write(`PASS 刷新列表 ${mutation.field} 错配0成功\n`);
  }
}

check("页面明确边界且关键操作至少44px", () => {
  assert.deepEqual(pendingEligibility, { before: true, during: true });
  assert.match(viewSource, />\s*生成新版本\s*</);
  assert.match(viewSource, /v-if="canExecuteRevision"/);
  assert.match(viewSource, /:loading="executingRevisionIntentKey !== null"/);
  assert.match(viewSource, /loading-text="正在生成新版本"/);
  assert.match(viewSource, /:disabled="executingRevisionIntentKey !== null"/);
  assert.match(viewSource, /role="status"/);
  assert.match(viewSource, /aria-live="polite"/);
  assert.match(viewSource, /正在生成新版本，请勿重复提交/);
  assert.match(viewSource, /不会覆盖原稿/);
  assert.match(viewSource, /本操作不是发布/);
  assert.match(viewSource, /\.revision-execute-button\s*\{[^}]*min-height:\s*44px/s);
  for (const forbidden of ["已发布", "已生成视频", "已计费"]) {
    assert.equal(viewSource.includes(forbidden), false);
  }
});

assert.equal(
  listContractLeaks.length,
  0,
  `刷新列表节点必须与已验证的服务端完整子包事实一致；泄漏字段：${listContractLeaks.map(({ mutation }) => mutation.field).join(", ")}`,
);

console.log(`QA revision-execute checks: ${passed} passed`);
