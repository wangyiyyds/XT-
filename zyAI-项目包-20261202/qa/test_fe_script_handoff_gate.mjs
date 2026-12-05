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
  const markerStart = source.indexOf(`function ${name}(`);
  assert.notEqual(markerStart, -1, `${name} must exist`);
  const start = source.slice(markerStart - 6, markerStart) === "async "
    ? markerStart - 6
    : markerStart;
  const parametersStart = source.indexOf("(", markerStart);
  let parametersDepth = 0;
  let parametersEnd = -1;
  for (let index = parametersStart; index < source.length; index += 1) {
    if (source[index] === "(") parametersDepth += 1;
    if (source[index] === ")") parametersDepth -= 1;
    if (parametersDepth === 0) {
      parametersEnd = index;
      break;
    }
  }
  const bodyStart = source.indexOf("{", parametersEnd);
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
  throw new Error(`${name} callback is incomplete`);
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

const frontendRoot = new URL("../frontend/", import.meta.url);
const typesSource = fs.readFileSync(new URL("src/types/contentMarketing.ts", frontendRoot), "utf8");
const apiSourceRaw = fs.readFileSync(new URL("src/api/contentMarketing.ts", frontendRoot), "utf8");
const viewSource = fs.readFileSync(new URL("src/views/content/MatrixDailyTaskView.vue", frontendRoot), "utf8");
const intentSource = fs.readFileSync(new URL("src/utils/idempotencyIntent.ts", frontendRoot), "utf8");
const types = await importTypeScript(typesSource, "types");

const expectation = {
  taskId: 71,
  packageId: 111,
  packageVersion: 4,
  topicId: 31,
  matrixIdentityVersionId: 51,
};
const confirmedPackage = {
  id: 111,
  version: 4,
  matrix_identity_version_id: 51,
  status: "confirmed",
  confirmed_at: "2026-08-03T08:00:00Z",
};
const draftResponse = {
  handoff_state: "script_draft_ready",
  persisted: true,
  requires_script_plan: true,
  video_task_created: false,
  queued: false,
  generated: false,
  package_id: 111,
  package_version: 4,
  task_id: 71,
  topic_id: 31,
  matrix_identity_version_id: 51,
  script_id: 191,
  script_status: "draft",
};
const confirmedResponse = {
  ...draftResponse,
  handoff_state: "script_confirmed_ready",
  requires_script_plan: false,
  script_status: "confirmed",
};

check("13字段草稿响应严格通过", () => {
  assert.equal(Object.keys(draftResponse).length, 13);
  assert.deepEqual(types.parseScriptDraftHandoffResponse(draftResponse, expectation), draftResponse);
});
check("13字段已确认响应严格通过", () => {
  assert.deepEqual(types.parseScriptDraftHandoffResponse(confirmedResponse, expectation), confirmedResponse);
});

const malformedResponses = [];
for (const key of Object.keys(draftResponse)) {
  const response = { ...draftResponse };
  delete response[key];
  malformedResponses.push([`缺少 ${key}`, response]);
}
malformedResponses.push(
  ["额外 agent_id", { ...draftResponse, agent_id: 3 }],
  ["额外 account_id", { ...draftResponse, account_id: 3 }],
  ["伪造发布字段", { ...draftResponse, published: true }],
  ["persisted=false", { ...draftResponse, persisted: false }],
  ["video_task_created=true", { ...draftResponse, video_task_created: true }],
  ["queued=true", { ...draftResponse, queued: true }],
  ["generated=true", { ...draftResponse, generated: true }],
  ["草稿状态冒充已确认", { ...draftResponse, handoff_state: "script_confirmed_ready" }],
  ["已确认状态要求ScriptPlan", { ...confirmedResponse, requires_script_plan: true }],
  ["包ID错配", { ...draftResponse, package_id: 112 }],
  ["包版本错配", { ...draftResponse, package_version: 5 }],
  ["任务错配", { ...draftResponse, task_id: 72 }],
  ["topic错配", { ...draftResponse, topic_id: 32 }],
  ["identity错配", { ...draftResponse, matrix_identity_version_id: 52 }],
  ["script_id为0", { ...draftResponse, script_id: 0 }],
  ["script_id为字符串", { ...draftResponse, script_id: "191" }],
);
for (const [name, response] of malformedResponses) {
  check(`${name} fail-closed`, () => {
    assert.throws(
      () => types.parseScriptDraftHandoffResponse(response, expectation),
      (error) => error?.name === "ScriptDraftHandoffContractError",
    );
  });
}

for (const [status, expected] of [
  [401, "forbidden"], [403, "forbidden"], [404, "not_found"],
  [409, "conflict"], [422, "invalid"], [undefined, "weak"], [500, "failed"],
]) {
  check(`HTTP ${String(status)} 映射 ${expected}`, () => {
    assert.equal(types.scriptDraftHandoffFailureStatus(status), expected);
  });
}

const memory = new Map();
globalThis.sessionStorage = {
  getItem: (key) => memory.get(key) ?? null,
  setItem: (key, value) => memory.set(key, value),
  removeItem: (key) => memory.delete(key),
};
const intents = await importTypeScript(intentSource, "intents");
let uuid = 0;
const intentStore = intents.createIdempotencyIntentStore(globalThis.sessionStorage, () => `qa-${++uuid}`);
check("同账号同指纹稳定重放且变更指纹换键", () => {
  const action = "package-script-draft:71:111";
  const first = intentStore.get(3, action, "[71,111,4,31,51]");
  assert.deepEqual(intentStore.get(3, action, "[71,111,4,31,51]"), first);
  assert.notEqual(intentStore.get(3, action, "[71,111,5,31,51]").key, first.key);
});
check("A/B认证账号使用不同会话槽和请求键", () => {
  const action = "package-script-draft:71:111";
  const accountA = intentStore.get(3, action, "[71,111,4,31,51]");
  const accountB = intentStore.get(4, action, "[71,111,4,31,51]");
  assert.notEqual(accountA.key, accountB.key);
  assert.equal([...memory.keys()].some((key) => key.endsWith(":3")), true);
  assert.equal([...memory.keys()].some((key) => key.endsWith(":4")), true);
});

let postArgs = null;
let postResponse = draftResponse;
globalThis.__qaScriptHttp = {
  post: async (...args) => {
    postArgs = args;
    return { data: postResponse };
  },
};
globalThis.__qaScriptTypes = {
  parseRevisionPreflightResponse: types.parseRevisionPreflightResponse,
  parseScriptDraftHandoffResponse: types.parseScriptDraftHandoffResponse,
};
globalThis.__qaPackageRead = {
  parsePackageDetailResponse: () => {},
  parsePackageListResponse: () => {},
};
const apiSource = apiSourceRaw
  .replace('import { api } from "./client";', "const api = globalThis.__qaScriptHttp;")
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__qaScriptTypes;",
  )
  .replace('await import("../types/contentMarketing")', "globalThis.__qaScriptTypes")
  .replace(
    'import { parsePackageDetailResponse, parsePackageListResponse } from "../utils/packageRead";',
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__qaPackageRead;",
  );
const api = await importTypeScript(apiSource, "api");

await checkAsync("POST仅空体、冻结路径和Idempotency-Key", async () => {
  postArgs = null;
  postResponse = draftResponse;
  await api.createDailyContentScriptDraftHandoff(71, confirmedPackage, 31, "qa-script-key-A");
  assert.deepEqual(postArgs, [
    "/content-marketing/tasks/71/packages/111/script-draft-handoff",
    {},
    { headers: { "Idempotency-Key": "qa-script-key-A" } },
  ]);
});
await checkAsync("空幂等键在网络前拒绝", async () => {
  postArgs = null;
  await assert.rejects(
    () => api.createDailyContentScriptDraftHandoff(71, confirmedPackage, 31, ""),
    /invalid/i,
  );
  assert.equal(postArgs, null);
});
await checkAsync("API层契约错配不返回页面", async () => {
  postResponse = { ...draftResponse, topic_id: 99 };
  await assert.rejects(
    () => api.createDailyContentScriptDraftHandoff(71, confirmedPackage, 31, "qa-script-key-B"),
    (error) => error?.name === "ScriptDraftHandoffContractError",
  );
});

const computedSource = extractComputedCallback(viewSource, "canHandoffScript");
const eligibilityHarness = `
const computed = (read) => ({ get value() { return read(); } });
const task = { value: { id: 71, topic_id: 31, status: "partial" } };
const packageDetail = { value: { data: ${JSON.stringify(confirmedPackage)} } };
const selectedTarget = { value: { status: "succeeded" } };
const store = { task: { status: "ready" } };
const scriptHandoff = { value: { status: "idle", data: null, error: null } };
const canHandoffScript = computed(${computedSource});
const states = { valid: canHandoffScript.value };
task.value = { ...task.value, status: "draft" }; states.taskDraft = canHandoffScript.value;
task.value = { ...task.value, status: "succeeded" }; selectedTarget.value = { status: "failed" }; states.targetFailed = canHandoffScript.value;
selectedTarget.value = { status: "succeeded" }; packageDetail.value.data = { ...packageDetail.value.data, status: "ready_for_review" }; states.notConfirmed = canHandoffScript.value;
packageDetail.value.data = { ...packageDetail.value.data, status: "confirmed", confirmed_at: null }; states.noConfirmedAt = canHandoffScript.value;
packageDetail.value.data = ${JSON.stringify(confirmedPackage)}; task.value = { ...task.value, topic_id: 0 }; states.badTopic = canHandoffScript.value;
task.value = { ...task.value, topic_id: 31 }; store.task.status = "failed"; states.weakTask = canHandoffScript.value;
store.task.status = "ready";
scriptHandoff.value.status = "not_found"; states.notFound = canHandoffScript.value;
scriptHandoff.value.status = "conflict"; states.conflict = canHandoffScript.value;
scriptHandoff.value.status = "invalid"; states.invalid = canHandoffScript.value;
export default states;
`;
await checkAsync("仅服务端confirmed且目标完成时开放交接", async () => {
  const states = (await importTypeScript(eligibilityHarness, "eligibility")).default;
  assert.deepEqual(states, {
    valid: true,
    taskDraft: false,
    targetFailed: false,
    notConfirmed: false,
    noConfirmedAt: false,
    badTopic: false,
    weakTask: false,
    notFound: false,
    conflict: false,
    invalid: false,
  });
});

await checkAsync("确定性失败唯一重读先清旧态再取当前包", async () => {
  const reloadSource = extractFunction(viewSource, "reloadScriptHandoffPackage");
  const result = (await importTypeScript(`
const selectedPackageId = { value: 111 };
const scriptHandoff = { value: { status: "conflict", data: null, error: "stale" } };
const calls = [];
function resetScriptHandoff() {
  calls.push("reset");
  scriptHandoff.value = { status: "idle", data: null, error: null };
}
async function loadPackageDetail(packageId) {
  calls.push(["load", packageId, scriptHandoff.value.status]);
}
${reloadSource}
await reloadScriptHandoffPackage();
export default { calls, handoff: scriptHandoff.value };
`, "reload-deterministic")).default;
  assert.deepEqual(result, {
    calls: ["reset", ["load", 111, "idle"]],
    handoff: { status: "idle", data: null, error: null },
  });
});

const functions = [
  "resetScriptHandoff",
  "scriptHandoffIntentAction",
  "scriptHandoffIntentFingerprint",
  "scriptHandoffRoute",
  "scriptHandoffStillCurrent",
  "submitScriptDraftHandoff",
].map((name) => extractFunction(viewSource, name)).join("\n");

async function runScenario({ mode = "draft", late = null, replay = false, existing = false, deterministicRetry = false } = {}) {
  const harness = `
const auth = { user: { id: 3 } };
const taskId = { value: 71 };
const task = { value: { id: 71, topic_id: 31, status: "partial" } };
const selectedPackageId = { value: 111 };
const packageDetail = { value: { status: "ready", data: ${JSON.stringify(confirmedPackage)}, error: null } };
const packages = { value: { status: "ready", data: { items: [{ id: 111 }] }, error: null } };
const scriptHandoff = { value: ${existing
    ? `{ status: "draft_ready", data: ${JSON.stringify(draftResponse)}, error: null }`
    : '{ status: "idle", data: null, error: null }'} };
const selectedTarget = { value: { status: "succeeded" } };
const store = { task: { status: "ready" } };
const computed = (read) => ({ get value() { return read(); } });
const canHandoffScript = computed(${computedSource});
const scriptHandoffIntentKey = { value: null };
let revision = 0;
const scriptHandoffGate = {
  begin(accountId, currentTaskId) { return { revision: ++revision, accountId, taskId: currentTaskId }; },
  accepts(token, accountId, currentTaskId) { return token.revision === revision && token.accountId === accountId && token.taskId === currentTaskId; },
  reset() { revision += 1; },
};
const routes = [];
const router = { push: async (path) => { routes.push(path); } };
const intent = { fingerprint: "[71,111,4,31,51]", key: "qa-stable-key" };
const intentCalls = [];
const requestArgs = [];
let clearCalls = 0;
const getIdempotencyIntent = (...args) => { intentCalls.push(args); return intent; };
const clearIdempotencyIntent = () => { clearCalls += 1; return true; };
class IdempotencyStorageError extends Error {}
class ScriptDraftHandoffContractError extends Error {}
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const scriptDraftHandoffFailureStatus = (status) => {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
};
const errorMessage = () => "request failed";
function resetRevisionPreflight() {}
function resetPackageConfirmation() {}
function resetPackageState() {
  selectedPackageId.value = null;
  packageDetail.value = { status: "idle", data: null, error: null };
  packages.value = { status: "idle", data: null, error: null };
}
${functions}
const draftResponse = ${JSON.stringify(draftResponse)};
const confirmedResponse = ${JSON.stringify(confirmedResponse)};
const mode = ${JSON.stringify(mode)};
const replay = ${JSON.stringify(replay)};
let postCalls = 0;
let release;
function resultFor(call) {
  if (replay && call > 1) return draftResponse;
  if (mode === "draft") return draftResponse;
  if (mode === "confirmed") return confirmedResponse;
  if (mode === "contract") throw new ScriptDraftHandoffContractError();
  const status = mode === "network" ? undefined : Number(mode);
  throw { isAxiosError: true, response: status === undefined ? undefined : { status } };
}
const createDailyContentScriptDraftHandoff = async (...args) => {
  postCalls += 1;
  requestArgs.push(args);
  if (replay && postCalls > 1) return resultFor(postCalls);
  return new Promise((resolve, reject) => {
    release = () => { try { resolve(resultFor(postCalls)); } catch (error) { reject(error); } };
  });
};
const first = submitScriptDraftHandoff();
await Promise.resolve();
const pending = { status: scriptHandoff.value.status, postCalls, key: scriptHandoffIntentKey.value };
await submitScriptDraftHandoff();
const duplicateCalls = postCalls;
if (${JSON.stringify(late)} === "account") auth.user = { id: 4 };
if (${JSON.stringify(late)} === "task") taskId.value = 72;
if (${JSON.stringify(late)} === "package") selectedPackageId.value = 112;
if (${JSON.stringify(late)} === "version") packageDetail.value.data.version = 5;
if (${JSON.stringify(late)} === "topic") task.value.topic_id = 32;
if (${JSON.stringify(late)} === "identity") packageDetail.value.data.matrix_identity_version_id = 52;
if (release) release();
await first;
const afterFirst = { ...scriptHandoff.value };
if (${JSON.stringify(deterministicRetry)}) await submitScriptDraftHandoff();
if (replay && !${JSON.stringify(late)}) await submitScriptDraftHandoff();
export default { pending, duplicateCalls, postCalls, requestArgs, intentCalls, clearCalls, routes, afterFirst, final: scriptHandoff.value, packages: packages.value, selectedPackageId: selectedPackageId.value };
`;
  return (await importTypeScript(harness, `scenario-${mode}-${late}-${replay}-${existing}`)).default;
}

await checkAsync("pending保留按钮状态且重复点击仅一请求", async () => {
  const result = await runScenario();
  assert.deepEqual(result.pending, { status: "loading", postCalls: 1, key: "qa-stable-key" });
  assert.equal(result.duplicateCalls, 1);
  assert.deepEqual(result.intentCalls[0], [3, "package-script-draft:71:111", "[71,111,4,31,51]"]);
  assert.deepEqual(result.requestArgs[0], [71, confirmedPackage, 31, "qa-stable-key"]);
});
for (const [mode, route, status] of [
  ["draft", "/content/scripts/191/edit", "draft_ready"],
  ["confirmed", "/content/scripts/191/video", "confirmed_ready"],
]) {
  await checkAsync(`${mode}仅进入对应路由`, async () => {
    const result = await runScenario({ mode });
    assert.deepEqual(result.routes, [route]);
    assert.equal(result.final.status, status);
    assert.equal(result.clearCalls, 1);
  });
}
for (const mode of ["404", "409", "422"]) {
  await checkAsync(`${mode}保留confirmed旧快照也不能再次主POST`, async () => {
    const result = await runScenario({ mode, deterministicRetry: true });
    assert.equal(result.postCalls, 1);
    assert.deepEqual(result.routes, []);
    assert.equal(result.final.status, mode === "404" ? "not_found" : mode === "409" ? "conflict" : "invalid");
  });
}
await checkAsync("已验证草稿再次点击仅继续编辑且不重复POST", async () => {
  const result = await runScenario({ existing: true });
  assert.equal(result.postCalls, 0);
  assert.deepEqual(result.routes, ["/content/scripts/191/edit", "/content/scripts/191/edit"]);
});
for (const [mode, expected, cleared] of [
  ["contract", "failed", 0], ["404", "not_found", 1], ["409", "conflict", 1],
  ["422", "invalid", 1], ["500", "failed", 0], ["network", "weak", 0],
]) {
  await checkAsync(`${mode}零伪成功零导航`, async () => {
    const result = await runScenario({ mode });
    assert.deepEqual(result.routes, []);
    assert.equal(result.final.status, expected);
    assert.equal(result.final.data, null);
    assert.equal(result.clearCalls, cleared);
  });
}
for (const mode of ["401", "403"]) {
  await checkAsync(`${mode}清除授权内容`, async () => {
    const result = await runScenario({ mode });
    assert.deepEqual(result.routes, []);
    assert.equal(result.final.status, "forbidden");
    assert.equal(result.packages.data, null);
    assert.equal(result.selectedPackageId, null);
    assert.equal(result.clearCalls, 1);
  });
}
for (const late of ["account", "task", "package", "version", "topic", "identity"]) {
  await checkAsync(`迟到 ${late} 响应丢弃`, async () => {
    const result = await runScenario({ late });
    assert.deepEqual(result.routes, []);
    assert.equal(result.clearCalls, 0);
    assert.notEqual(result.final.status, "draft_ready");
  });
}
for (const mode of ["network", "500"]) {
  await checkAsync(`${mode}未知结果同键安全重放`, async () => {
    const result = await runScenario({ mode, replay: true });
    assert.equal(result.postCalls, 2);
    assert.deepEqual(result.requestArgs.map((args) => args[3]), ["qa-stable-key", "qa-stable-key"]);
    assert.deepEqual(result.routes, ["/content/scripts/191/edit"]);
    assert.equal(result.final.status, "draft_ready");
  });
}

check("页面可访问性、44px和副作用边界文案存在", () => {
  assert.match(viewSource, /loading-text="正在准备分镜"/);
  assert.match(viewSource, /:disabled="scriptHandoffIntentKey !== null"/);
  assert.match(viewSource, /role="status"/);
  assert.match(viewSource, /aria-live="polite"/);
  assert.match(viewSource, /使用同一请求键重试/);
  assert.match(viewSource, /不会创建 VideoTask、调用模型、计费、进入队列、发布或部署/);
  assert.match(viewSource, /\.script-handoff-button\s*\{[^}]*min-height:\s*44px/s);
  assert.match(viewSource, /\.script-handoff-retry\s*:deep\(\.van-button\)\s*\{[^}]*min-height:\s*44px/s);
  assert.match(viewSource, /\.script-handoff\s*\{[^}]*min-width:\s*0/s);
  assert.doesNotMatch(viewSource, /\.script-handoff[^}]*position:\s*(?:fixed|absolute)/s);
  assert.equal(viewSource.match(/@action="reloadScriptHandoffPackage"/g)?.length, 3);
});
check("本门不引入真实副作用调用或虚假成功文案", () => {
  for (const forbidden of [
    "createVideoTask(", "queueVideoTask(", "publishVideo(", "chargeAccount(",
    "视频已生成", "已计费", "已发布", "已进入队列",
  ]) assert.equal(viewSource.includes(forbidden), false, `forbidden: ${forbidden}`);
});

console.log(`QA FE script-handoff checks: ${passed} passed`);
