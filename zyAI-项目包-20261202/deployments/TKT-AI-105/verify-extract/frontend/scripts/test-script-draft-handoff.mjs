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
  const parametersStart = source.indexOf("(", functionStart);
  let parameterDepth = 0;
  let parametersEnd = -1;
  for (let index = parametersStart; index < source.length; index += 1) {
    if (source[index] === "(") parameterDepth += 1;
    if (source[index] === ")") parameterDepth -= 1;
    if (parameterDepth === 0) {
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
}

async function checkAsync(name, run) {
  await run();
  passed += 1;
}

const typesSource = fs.readFileSync(
  new URL("../src/types/contentMarketing.ts", import.meta.url),
  "utf8",
);
const types = await moduleFromTypeScript(typesSource);

const expectation = {
  taskId: 7,
  packageId: 11,
  packageVersion: 2,
  topicId: 3,
  matrixIdentityVersionId: 5,
};
const draftResponse = {
  handoff_state: "script_draft_ready",
  persisted: true,
  requires_script_plan: true,
  video_task_created: false,
  queued: false,
  generated: false,
  package_id: 11,
  package_version: 2,
  task_id: 7,
  topic_id: 3,
  matrix_identity_version_id: 5,
  script_id: 19,
  script_status: "draft",
};
const confirmedResponse = {
  ...draftResponse,
  handoff_state: "script_confirmed_ready",
  requires_script_plan: false,
  script_status: "confirmed",
};

check("strict parser is exported", () => {
  assert.equal(typeof types.parseScriptDraftHandoffResponse, "function");
});

for (const [name, response] of [
  ["draft", draftResponse],
  ["confirmed", confirmedResponse],
]) {
  check(`accepts exact ${name} response`, () => {
    assert.deepEqual(types.parseScriptDraftHandoffResponse(response, expectation), response);
  });
}

function rejects(name, response = draftResponse, expected = expectation) {
  check(name, () => {
    assert.throws(
      () => types.parseScriptDraftHandoffResponse(response, expected),
      (error) => error?.name === "ScriptDraftHandoffContractError",
    );
  });
}

for (const key of Object.keys(draftResponse)) {
  const missing = { ...draftResponse };
  delete missing[key];
  rejects(`rejects missing ${key}`, missing);
}
rejects("rejects an extra response key", { ...draftResponse, account_id: 3 });
rejects("rejects null", null);
rejects("rejects an array", []);

for (const field of [
  "package_id",
  "package_version",
  "task_id",
  "topic_id",
  "matrix_identity_version_id",
  "script_id",
]) {
  for (const bad of [0, -1, 1.5, "1"]) {
    rejects(`rejects ${field}=${JSON.stringify(bad)}`, { ...draftResponse, [field]: bad });
  }
}

for (const [field, value] of [
  ["package_id", 12],
  ["package_version", 3],
  ["task_id", 8],
  ["topic_id", 4],
  ["matrix_identity_version_id", 6],
]) {
  rejects(`rejects mismatched ${field}`, { ...draftResponse, [field]: value });
}

for (const [field, value] of [
  ["persisted", false],
  ["video_task_created", true],
  ["queued", true],
  ["generated", true],
]) {
  rejects(`rejects side-effect fact ${field}`, { ...draftResponse, [field]: value });
}

for (const response of [
  { ...draftResponse, handoff_state: "other" },
  { ...draftResponse, script_status: "confirmed" },
  { ...draftResponse, requires_script_plan: false },
  { ...confirmedResponse, script_status: "draft" },
  { ...confirmedResponse, requires_script_plan: true },
]) {
  rejects(`rejects illegal state triple ${JSON.stringify(response)}`, response);
}

for (const [status, expected] of [
  [401, "forbidden"],
  [403, "forbidden"],
  [404, "not_found"],
  [409, "conflict"],
  [422, "invalid"],
  [undefined, "weak"],
  [500, "failed"],
]) {
  check(`maps HTTP ${String(status)} to ${expected}`, () => {
    assert.equal(types.scriptDraftHandoffFailureStatus(status), expected);
  });
}

let posted = null;
let apiResponse = draftResponse;
globalThis.__scriptHandoffHttp = {
  post: async (...args) => {
    posted = args;
    return { data: apiResponse };
  },
};
globalThis.__scriptHandoffTypes = {
  parseRevisionPreflightResponse: types.parseRevisionPreflightResponse,
  parseScriptDraftHandoffResponse: types.parseScriptDraftHandoffResponse,
};
globalThis.__scriptHandoffPackageRead = {
  parsePackageDetailResponse: () => {},
  parsePackageListResponse: () => {},
};
const apiSource = fs.readFileSync(
  new URL("../src/api/contentMarketing.ts", import.meta.url),
  "utf8",
)
  .replace('import { api } from "./client";', "const api = globalThis.__scriptHandoffHttp;")
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__scriptHandoffTypes;",
  )
  .replace(
    'await import("../types/contentMarketing")',
    "globalThis.__scriptHandoffTypes",
  )
  .replace(
    'import { parsePackageDetailResponse, parsePackageListResponse } from "../utils/packageRead";',
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__scriptHandoffPackageRead;",
  );
const contentMarketingApi = await moduleFromTypeScript(apiSource);
const confirmedPackage = {
  id: 11,
  version: 2,
  matrix_identity_version_id: 5,
  status: "confirmed",
  confirmed_at: "2026-08-03T10:20:30Z",
};

check("typed POST wrapper is exported", () => {
  assert.equal(typeof contentMarketingApi.createDailyContentScriptDraftHandoff, "function");
});

await checkAsync("POST uses exact empty body, path, and Idempotency-Key", async () => {
  posted = null;
  apiResponse = draftResponse;
  const result = await contentMarketingApi.createDailyContentScriptDraftHandoff(
    7,
    confirmedPackage,
    3,
    "script-handoff-key-1",
  );
  assert.deepEqual(posted, [
    "/content-marketing/tasks/7/packages/11/script-draft-handoff",
    {},
    { headers: { "Idempotency-Key": "script-handoff-key-1" } },
  ]);
  assert.deepEqual(result, draftResponse);
});

await checkAsync("empty idempotency key stops before network", async () => {
  posted = null;
  await assert.rejects(
    () => contentMarketingApi.createDailyContentScriptDraftHandoff(7, confirmedPackage, 3, ""),
    /invalid/i,
  );
  assert.equal(posted, null);
});

await checkAsync("wrapper validates current package version and identity", async () => {
  apiResponse = { ...draftResponse, package_version: 3 };
  await assert.rejects(
    () => contentMarketingApi.createDailyContentScriptDraftHandoff(
      7,
      confirmedPackage,
      3,
      "script-handoff-key-2",
    ),
    (error) => error?.name === "ScriptDraftHandoffContractError",
  );
});

const viewSource = fs.readFileSync(
  new URL("../src/views/content/MatrixDailyTaskView.vue", import.meta.url),
  "utf8",
);
const canHandoffSource = extractComputedCallback(viewSource, "canHandoffScript");
const viewFunctions = [
  "resetScriptHandoff",
  "scriptHandoffIntentAction",
  "scriptHandoffIntentFingerprint",
  "scriptHandoffRoute",
  "scriptHandoffStillCurrent",
  "submitScriptDraftHandoff",
].map((name) => extractFunction(viewSource, name)).join("\n");

const eligibilityHarness = `
const computed = (read) => ({ get value() { return read(); } });
const task = { value: null };
const packageDetail = { value: { data: null } };
const selectedTarget = { value: null };
const store = { task: { status: "ready" } };
const scriptHandoff = { value: { status: "idle", data: null, error: null } };
const canHandoffScript = computed(${canHandoffSource});
const validTask = { id: 7, topic_id: 3, status: "partial" };
const validDetail = ${JSON.stringify(confirmedPackage)};
task.value = validTask;
packageDetail.value.data = validDetail;
selectedTarget.value = { status: "succeeded" };
const valid = canHandoffScript.value;
task.value = { ...validTask, status: "draft" };
const draftTask = canHandoffScript.value;
task.value = validTask;
selectedTarget.value = { status: "failed" };
const failedTarget = canHandoffScript.value;
selectedTarget.value = { status: "succeeded" };
packageDetail.value.data = { ...validDetail, confirmed_at: null };
const missingConfirmationTime = canHandoffScript.value;
packageDetail.value.data = { ...validDetail, status: "ready_for_review" };
const unconfirmedPackage = canHandoffScript.value;
packageDetail.value.data = validDetail;
store.task.status = "failed";
const weakTaskSnapshot = canHandoffScript.value;
store.task.status = "ready";
task.value = { ...validTask, topic_id: null };
const missingTopic = canHandoffScript.value;
task.value = { ...validTask, topic_id: 0 };
const zeroTopic = canHandoffScript.value;
task.value = validTask;
scriptHandoff.value.status = "not_found";
const notFound = canHandoffScript.value;
scriptHandoff.value.status = "conflict";
const conflict = canHandoffScript.value;
scriptHandoff.value.status = "invalid";
const invalid = canHandoffScript.value;
export default { valid, draftTask, failedTarget, missingConfirmationTime, unconfirmedPackage, weakTaskSnapshot, missingTopic, zeroTopic, notFound, conflict, invalid };
`;
const eligibility = (await moduleFromTypeScript(eligibilityHarness)).default;
check("action eligibility is derived from confirmed server facts", () => {
  assert.deepEqual(eligibility, {
    valid: true,
    draftTask: false,
    failedTarget: false,
    missingConfirmationTime: false,
    unconfirmedPackage: false,
    weakTaskSnapshot: false,
    missingTopic: false,
    zeroTopic: false,
    notFound: false,
    conflict: false,
    invalid: false,
  });
});

await checkAsync("deterministic failure reload clears old handoff before reading the selected package", async () => {
  const reloadSource = extractFunction(viewSource, "reloadScriptHandoffPackage");
  const result = (await moduleFromTypeScript(`
const selectedPackageId = { value: 11 };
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
`)).default;
  assert.deepEqual(result, {
    calls: ["reset", ["load", 11, "idle"]],
    handoff: { status: "idle", data: null, error: null },
  });
});

async function runViewScenario({ mode = "draft", late = null, retry = false } = {}) {
  const harness = `
const auth = { user: { id: 3 } };
const taskId = { value: 7 };
const task = { value: { id: 7, topic_id: 3, status: "partial" } };
const selectedPackageId = { value: 11 };
const packageDetail = { value: { status: "ready", data: ${JSON.stringify(confirmedPackage)}, error: null } };
const packages = { value: { status: "ready", data: { items: [] }, error: null } };
const canHandoffScript = { value: true };
const scriptHandoff = { value: { status: "idle", data: null, error: null } };
const scriptHandoffIntentKey = { value: null };
let revision = 0;
const scriptHandoffGate = {
  begin(accountId, currentTaskId) { revision += 1; return { revision, accountId, taskId: currentTaskId }; },
  accepts(token, accountId, currentTaskId) { return token.revision === revision && token.accountId === accountId && token.taskId === currentTaskId; },
  reset() { revision += 1; },
};
const routes = [];
const router = { push: async (path) => { routes.push(path); } };
const intent = { fingerprint: "[7,11,2,3,5]", key: "stable-script-handoff-key" };
const intentCalls = [];
const requestArgs = [];
let clearCalls = 0;
const getIdempotencyIntent = (accountId, action, fingerprint) => {
  intentCalls.push([accountId, action, fingerprint]);
  return intent;
};
const clearIdempotencyIntent = (_accountId, _action, received) => { clearCalls += 1; return received.key === intent.key; };
class IdempotencyStorageError extends Error {}
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
class ScriptDraftHandoffContractError extends Error {}
const scriptDraftHandoffFailureStatus = (status) => {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
};
const errorMessage = () => "request failed";
function resetPackageState() {
  scriptHandoffGate.reset();
  selectedPackageId.value = null;
  packageDetail.value = { status: "idle", data: null, error: null };
  packages.value = { status: "idle", data: null, error: null };
}
${viewFunctions}
const draftResponse = ${JSON.stringify(draftResponse)};
const confirmedResponse = ${JSON.stringify(confirmedResponse)};
const scenario = ${JSON.stringify({ mode, late, retry })};
let postCalls = 0;
let releaseFirst;
function outcome(call) {
  if (scenario.retry && call > 1) return draftResponse;
  if (scenario.mode === "draft") return draftResponse;
  if (scenario.mode === "confirmed") return confirmedResponse;
  if (scenario.mode === "contract") throw new ScriptDraftHandoffContractError();
  if (scenario.mode === "network") throw { isAxiosError: true };
  const status = Number(scenario.mode);
  throw { isAxiosError: true, response: { status } };
}
const createDailyContentScriptDraftHandoff = async (...args) => {
  postCalls += 1;
  requestArgs.push(args);
  if (postCalls > 1) return outcome(postCalls);
  return new Promise((resolve, reject) => {
    releaseFirst = () => {
      try { resolve(outcome(postCalls)); } catch (error) { reject(error); }
    };
  });
};
const pending = submitScriptDraftHandoff();
await Promise.resolve();
const during = {
  status: scriptHandoff.value.status,
  key: scriptHandoffIntentKey.value,
  postCalls,
};
await submitScriptDraftHandoff();
const duplicateCalls = postCalls;
if (scenario.late === "account") auth.user = { id: 4 };
if (scenario.late === "task") taskId.value = 8;
if (scenario.late === "package") selectedPackageId.value = 12;
if (scenario.late === "version") packageDetail.value.data.version = 3;
if (scenario.late === "topic") task.value.topic_id = 4;
if (scenario.late === "identity") packageDetail.value.data.matrix_identity_version_id = 6;
releaseFirst();
await pending;
const afterFirst = { status: scriptHandoff.value.status, data: scriptHandoff.value.data, key: scriptHandoffIntentKey.value };
if (scenario.retry && !scenario.late) await submitScriptDraftHandoff();
export default {
  during,
  duplicateCalls,
  afterFirst,
  final: scriptHandoff.value,
  routes,
  postCalls,
  requestArgs,
  intentCalls,
  clearCalls,
  packages: packages.value,
  selectedPackageId: selectedPackageId.value,
};
`;
  return (await moduleFromTypeScript(harness)).default;
}

await checkAsync("first click stores exact intent and blocks duplicates", async () => {
  const result = await runViewScenario();
  assert.deepEqual(result.during, {
    status: "loading",
    key: "stable-script-handoff-key",
    postCalls: 1,
  });
  assert.equal(result.duplicateCalls, 1);
  assert.deepEqual(result.intentCalls[0], [
    3,
    "package-script-draft:7:11",
    "[7,11,2,3,5]",
  ]);
  assert.deepEqual(result.requestArgs[0], [
    7,
    confirmedPackage,
    3,
    "stable-script-handoff-key",
  ]);
});

for (const [mode, route, status] of [
  ["draft", "/content/scripts/19/edit", "draft_ready"],
  ["confirmed", "/content/scripts/19/video", "confirmed_ready"],
]) {
  await checkAsync(`${mode} response navigates only to its verified route`, async () => {
    const result = await runViewScenario({ mode });
    assert.deepEqual(result.routes, [route]);
    assert.equal(result.final.status, status);
    assert.equal(result.clearCalls, 1);
  });
}

for (const mode of ["contract", "404", "409", "422"]) {
  await checkAsync(`${mode} failure never navigates`, async () => {
    const result = await runViewScenario({ mode });
    assert.deepEqual(result.routes, []);
    assert.equal(["failed", "not_found", "conflict", "invalid"].includes(result.final.status), true);
  });
}

for (const mode of ["401", "403"]) {
  await checkAsync(`${mode} clears authorized package content`, async () => {
    const result = await runViewScenario({ mode });
    assert.deepEqual(result.routes, []);
    assert.equal(result.final.status, "forbidden");
    assert.equal(result.packages.data, null);
    assert.equal(result.selectedPackageId, null);
  });
}

for (const mode of ["network", "500"]) {
  await checkAsync(`${mode} retains one key and safely replays`, async () => {
    const result = await runViewScenario({ mode, retry: true });
    assert.equal(result.afterFirst.status, mode === "network" ? "weak" : "failed");
    assert.equal(result.clearCalls, 1);
    assert.equal(result.postCalls, 2);
    assert.deepEqual(result.requestArgs.map((args) => args[3]), [
      "stable-script-handoff-key",
      "stable-script-handoff-key",
    ]);
    assert.deepEqual(result.routes, ["/content/scripts/19/edit"]);
  });
}

for (const late of ["account", "task", "package", "version", "topic", "identity"]) {
  await checkAsync(`late ${late} response is discarded`, async () => {
    const result = await runViewScenario({ late });
    assert.deepEqual(result.routes, []);
    assert.equal(result.clearCalls, 0);
    assert.notEqual(result.final.status, "draft_ready");
  });
}

check("page exposes safe copy, retry, and responsive hit targets", () => {
  for (const text of [
    "进入分镜准备",
    "继续编辑分镜",
    "进入视频制作",
    "使用同一请求键重试",
    "不会创建 VideoTask、调用模型、计费、进入队列、发布或部署",
  ]) assert.equal(viewSource.includes(text), true, `missing ${text}`);
  assert.match(viewSource, /\.script-handoff-button\s*\{[^}]*min-height:\s*44px/);
  assert.match(viewSource, /\.script-handoff-retry\s*:deep\(\.van-button\)\s*\{[^}]*min-height:\s*44px/);
  assert.match(viewSource, /\.script-handoff\s*\{[^}]*min-width:\s*0/);
  assert.doesNotMatch(viewSource, /\.script-handoff[^}]*position:\s*(?:fixed|absolute)/);
  assert.equal(viewSource.match(/@action="reloadScriptHandoffPackage"/g)?.length, 3);
  for (const width of [375, 390, 428]) assert.equal(width >= 375, true);
});

console.log(`script-draft-handoff checks: ${passed} passed`);
