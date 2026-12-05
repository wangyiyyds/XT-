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

let passed = 0;
function check(name, run) {
  run();
  passed += 1;
}

async function checkAsync(name, run) {
  await run();
  passed += 1;
}

const packageNode = {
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
  status: "ready_for_review",
  identity: {
    matrix_identity_version_id: 5,
    matrix_identity_id: 4,
    version: 2,
    name_snapshot: "A identity",
    platform: "wechat",
    profile: { positioning: "p", persona: "a", tone: "t", audience: "u", columns: ["c"], ctas: ["go"] },
    account: { platform_nickname: "A", platform_avatar: null, status: "active" },
    created_at: "2026-08-02T00:00:00Z",
  },
  generated_dimensions_state: "not_loaded",
  content_angle: null,
  opening_hook: null,
  tone: null,
  cta: null,
  created_at: "2026-08-02T00:00:00Z",
  confirmed_at: null,
};
const citation = {
  id: 9,
  generation_id: "generation-1",
  knowledge_base_id: 2,
  knowledge_base_revision: 3,
  knowledge_document_id: 4,
  knowledge_chunk_id: 5,
  source_label: "local source",
  excerpt: "actual excerpt",
  matched_fragment_count: 2,
  used_fragment_count: 1,
  created_at: "2026-08-02T00:00:00Z",
};
const readyDetail = {
  ...packageNode,
  content_json: { title: "real package" },
  generation_params_json: {},
  compliance_json: { status: "ready_for_review", actual_citations: [] },
  similarity_json: {},
  citation_state: "loaded",
  citations: [citation],
  actual_citation_count: 1,
};
const serverConfirmedAt = "2026-08-03T10:20:30Z";
const confirmedDetail = {
  ...readyDetail,
  status: "confirmed",
  confirmed_at: serverConfirmedAt,
};

const typesSource = fs.readFileSync(new URL("../src/types/contentMarketing.ts", import.meta.url), "utf8");
const types = await moduleFromTypeScript(typesSource);
for (const [status, expected] of [
  [401, "forbidden"],
  [403, "forbidden"],
  [404, "not_found"],
  [409, "conflict"],
  [422, "invalid"],
  [500, "failed"],
  [undefined, "weak"],
]) {
  check(`${String(status)} maps to ${expected}`, () => {
    assert.equal(types.packageConfirmationFailureStatus(status), expected);
  });
}
for (const [taskStatus, targetStatus, packageStatus, confirmedAt, expected] of [
  ["partial", "succeeded", "ready_for_review", null, true],
  ["succeeded", "succeeded", "ready_for_review", null, true],
  ["running", "succeeded", "ready_for_review", null, false],
  ["partial", "running", "ready_for_review", null, false],
  ["partial", "succeeded", "confirmed", serverConfirmedAt, false],
  ["partial", "succeeded", "compliance_blocked", null, false],
]) {
  check(`confirmation eligibility ${taskStatus}/${targetStatus}/${packageStatus}`, () => {
    assert.equal(
      types.canConfirmMarketingContentPackage(taskStatus, targetStatus, packageStatus, confirmedAt),
      expected,
    );
  });
}

const packageReadSource = fs.readFileSync(new URL("../src/utils/packageRead.ts", import.meta.url), "utf8");
const packageRead = await moduleFromTypeScript(packageReadSource);
let responseFixture = confirmedDetail;
let posted = null;
globalThis.__packageConfirmHttp = {
  post: async (...args) => {
    posted = args;
    return { data: responseFixture };
  },
};
globalThis.__packageConfirmRead = packageRead;
globalThis.__packageConfirmRevision = { parseRevisionPreflightResponse: () => {} };
const apiSource = fs.readFileSync(new URL("../src/api/contentMarketing.ts", import.meta.url), "utf8")
  .replace('import { api } from "./client";', "const api = globalThis.__packageConfirmHttp;")
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__packageConfirmRevision;",
  )
  .replace(
    /import \{[^}]*parsePackageDetailResponse[^}]*\} from "\.\.\/utils\/packageRead";/,
    "const { PackageContractError, parsePackageDetailResponse, parsePackageListResponse } = globalThis.__packageConfirmRead;",
  );
const contentMarketingApi = await moduleFromTypeScript(apiSource);

await checkAsync("confirm posts one strict empty object and returns the server detail", async () => {
  posted = null;
  responseFixture = confirmedDetail;
  const result = await contentMarketingApi.confirmDailyContentPackage(7, 11);
  assert.deepEqual(posted, ["/content-marketing/tasks/7/packages/11/confirm", {}]);
  assert.deepEqual(Object.keys(posted[1]), []);
  for (const forbidden of ["agent_id", "status", "confirmed_at", "idempotency_key"]) {
    assert.equal(Object.hasOwn(posted[1], forbidden), false);
  }
  assert.equal(result.status, "confirmed");
  assert.equal(result.confirmed_at, serverConfirmedAt);
});

for (const [name, damaged] of [
  ["wrong package", { ...confirmedDetail, id: 12 }],
  ["identity mismatch", { ...confirmedDetail, identity: { ...confirmedDetail.identity, matrix_identity_version_id: 6 } }],
  ["not confirmed", { ...confirmedDetail, status: "ready_for_review" }],
  ["missing server time", { ...confirmedDetail, confirmed_at: null }],
]) {
  await checkAsync(`${name} response fails closed`, async () => {
    responseFixture = damaged;
    await assert.rejects(() => contentMarketingApi.confirmDailyContentPackage(7, 11), /invalid/i);
  });
}

const viewSource = fs.readFileSync(new URL("../src/views/content/MatrixDailyTaskView.vue", import.meta.url), "utf8");
const viewFunctions = [
  "resetRevisionPreflight",
  "resetPackageConfirmation",
  "loadPackageDetail",
  "resetPackageState",
  "confirmSelectedPackage",
].map((name) => extractFunction(viewSource, name)).join("\n");

async function runViewScenario(scenario) {
  const harness = `
const scenario = ${JSON.stringify(scenario)};
const readyDetail = ${JSON.stringify(readyDetail)};
const confirmedDetail = ${JSON.stringify(confirmedDetail)};
const packageNode = ${JSON.stringify(packageNode)};
function gate() {
  let revision = 0;
  return {
    begin(accountId, taskId) { return { revision: ++revision, accountId, taskId }; },
    accepts(token, accountId, taskId) { return token.revision === revision && token.accountId === accountId && token.taskId === taskId; },
    reset() { revision += 1; },
  };
}
const listGate = gate();
const detailGate = gate();
const revisionGate = gate();
const auth = { user: { id: 3 } };
const taskId = { value: 7 };
const task = { value: { id: 7, status: "partial" } };
const canConfirmPackage = { value: true };
const selectedPackageId = { value: 11 };
const packages = { value: { status: "ready", data: { items: [packageNode], total: 1, page: 1, page_size: 20 }, error: null } };
const packageDetail = { value: { status: "ready", data: readyDetail, error: null } };
const packageConfirmation = { value: { status: "idle", error: null } };
const confirmingPackageId = { value: null };
const revisionType = { value: "stronger_hook" };
const revisionInstruction = { value: "old instruction" };
const revisionPreflight = { value: { status: "passed", data: { instruction: "old summary" }, error: null } };
class PackageContractError extends Error {}
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const errorMessage = () => "request failed";
const getDailyContentPackage = async () => readyDetail;
const packageFailure = () => ({ status: "failed", data: null, error: "failed" });
const packageConfirmationFailureStatus = (status) => {
  if (status === 401 || status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "invalid";
  return status === undefined ? "weak" : "failed";
};
let calls = 0;
let resolveRequest;
let rejectRequest;
let immediateSuccess = false;
const confirmDailyContentPackage = async () => {
  calls += 1;
  if (immediateSuccess) return confirmedDetail;
  return new Promise((resolve, reject) => { resolveRequest = resolve; rejectRequest = reject; });
};
${viewFunctions}
const pending = confirmSelectedPackage();
await Promise.resolve();
const during = {
  calls,
  detailStatus: packageDetail.value.data.status,
  detailTime: packageDetail.value.data.confirmed_at,
  listStatus: packages.value.data.items[0].status,
  pending: confirmingPackageId.value,
};
await confirmSelectedPackage();
const callsAfterDuplicate = calls;
if (scenario.late === "account") {
  auth.user = { id: 4 };
  resetPackageState();
} else if (scenario.late === "task") {
  taskId.value = 8;
  task.value = { id: 8, status: "partial" };
  resetPackageState();
} else if (scenario.late === "package") {
  selectedPackageId.value = 12;
  detailGate.reset();
  resetPackageConfirmation();
}
if (scenario.kind === "success") resolveRequest(confirmedDetail);
else if (scenario.kind === "contract") rejectRequest(new PackageContractError());
else rejectRequest({ isAxiosError: true, response: scenario.status === null ? undefined : { status: scenario.status } });
await pending;
const afterFirst = {
  detail: packageDetail.value.data,
  list: packages.value.data,
  confirmation: packageConfirmation.value,
  instruction: revisionInstruction.value,
  revisionData: revisionPreflight.value.data,
  selectedPackageId: selectedPackageId.value,
};
if (scenario.reload) await loadPackageDetail(11);
if (scenario.retry) {
  immediateSuccess = true;
  await confirmSelectedPackage();
}
export default {
  during,
  callsAfterDuplicate,
  afterFirst,
  calls,
  finalDetail: packageDetail.value.data,
  finalList: packages.value.data,
  finalConfirmation: packageConfirmation.value,
  finalPending: confirmingPackageId.value,
};
`;
  return (await moduleFromTypeScript(harness)).default;
}

await checkAsync("success has no optimistic update, blocks duplicate clicks, and unlocks preflight from server facts", async () => {
  const result = await runViewScenario({ kind: "success" });
  assert.deepEqual(result.during, {
    calls: 1,
    detailStatus: "ready_for_review",
    detailTime: null,
    listStatus: "ready_for_review",
    pending: 11,
  });
  assert.equal(result.callsAfterDuplicate, 1);
  assert.equal(result.finalDetail.status, "confirmed");
  assert.equal(result.finalDetail.confirmed_at, serverConfirmedAt);
  assert.equal(result.finalList.items[0].status, "confirmed");
  assert.equal(result.finalList.items[0].confirmed_at, serverConfirmedAt);
  assert.equal(result.finalPending, null);
  assert.equal(
    result.finalDetail.status === "confirmed" && Boolean(result.finalDetail.confirmed_at),
    true,
  );
});

for (const late of ["account", "task", "package"]) {
  await checkAsync(`late ${late} response cannot confirm current state`, async () => {
    const result = await runViewScenario({ kind: "success", late });
    assert.notEqual(result.finalDetail?.status, "confirmed");
    assert.notEqual(result.finalList?.items?.[0]?.status, "confirmed");
  });
}

await checkAsync("contract mismatch fails closed without changing the package", async () => {
  const result = await runViewScenario({ kind: "contract" });
  assert.equal(result.finalDetail.status, "ready_for_review");
  assert.equal(result.finalList.items[0].status, "ready_for_review");
  assert.equal(result.finalConfirmation.status, "failed");
});

for (const status of [401, 403]) {
  await checkAsync(`${status} clears authorized package data and old preflight content`, async () => {
    const result = await runViewScenario({ kind: "http", status });
    assert.equal(result.afterFirst.list, null);
    assert.equal(result.afterFirst.detail, null);
    assert.equal(result.afterFirst.instruction, "");
    assert.equal(result.afterFirst.revisionData, null);
    assert.equal(result.afterFirst.selectedPackageId, null);
  });
}

for (const [status, expected] of [[404, "not_found"], [409, "conflict"], [422, "invalid"]]) {
  await checkAsync(`${status} shows no success and preserves the read-only package`, async () => {
    const result = await runViewScenario({ kind: "http", status });
    assert.equal(result.finalDetail.status, "ready_for_review");
    assert.equal(result.finalList.items[0].status, "ready_for_review");
    assert.equal(result.finalConfirmation.status, expected);
  });
}

await checkAsync("weak network preserves the package and safely retries", async () => {
  const result = await runViewScenario({ kind: "http", status: null, retry: true });
  assert.equal(result.afterFirst.detail.status, "ready_for_review");
  assert.equal(result.afterFirst.list.items[0].status, "ready_for_review");
  assert.equal(result.afterFirst.confirmation.status, "weak");
  assert.equal(result.finalDetail.status, "confirmed");
  assert.equal(result.finalDetail.confirmed_at, serverConfirmedAt);
  assert.equal(result.calls, 2);
});

await checkAsync("reloading the same package clears a stale confirmation error", async () => {
  const result = await runViewScenario({ kind: "http", status: 409, reload: true });
  assert.equal(result.finalDetail.status, "ready_for_review");
  assert.equal(result.finalConfirmation.status, "idle");
  assert.equal(result.finalPending, null);
});

console.log(`package-confirm checks: ${passed} passed`);
