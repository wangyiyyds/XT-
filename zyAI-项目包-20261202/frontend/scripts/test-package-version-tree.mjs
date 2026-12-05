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

function identity(versionId, identityId, name) {
  return {
    matrix_identity_version_id: versionId,
    matrix_identity_id: identityId,
    version: 1,
    name_snapshot: name,
    platform: "wechat",
    profile: { positioning: null, persona: null, tone: null, audience: null, columns: null, ctas: null },
    account: { platform_nickname: name, platform_avatar: null, status: "active" },
    created_at: "2026-08-03T00:00:00Z",
  };
}

function node({
  id,
  identityVersionId,
  identityId,
  name,
  targetId,
  targetOrdinal,
  version = 1,
  parentPackageId = null,
  generationType = "original",
  rewriteType = null,
  status = "confirmed",
  taskId = 7,
}) {
  return {
    id,
    task_id: taskId,
    target_id: targetId,
    target_ordinal: targetOrdinal,
    matrix_identity_version_id: identityVersionId,
    playbook_version_id: 2,
    parent_package_id: parentPackageId,
    version,
    generation_type: generationType,
    rewrite_type: rewriteType,
    status,
    identity: identity(identityVersionId, identityId, name),
    generated_dimensions_state: "not_loaded",
    content_angle: null,
    opening_hook: null,
    tone: null,
    cta: null,
    citation_state: "not_loaded",
    citations: null,
    actual_citation_count: null,
    created_at: "2026-08-03T00:00:00Z",
    confirmed_at: status === "confirmed" ? "2026-08-03T01:00:00Z" : null,
  };
}

const a1 = node({ id: 11, identityVersionId: 5, identityId: 50, name: "账号 A", targetId: 101, targetOrdinal: 0 });
const a2 = node({
  id: 12,
  identityVersionId: 5,
  identityId: 50,
  name: "账号 A",
  targetId: 101,
  targetOrdinal: 0,
  version: 2,
  parentPackageId: 11,
  generationType: "rewrite",
  rewriteType: "condense",
});
const a3 = node({
  id: 13,
  identityVersionId: 5,
  identityId: 50,
  name: "账号 A",
  targetId: 101,
  targetOrdinal: 0,
  version: 4,
  parentPackageId: 12,
  generationType: "rewrite",
  rewriteType: "refresh",
});
const b1 = node({ id: 21, identityVersionId: 6, identityId: 60, name: "账号 B", targetId: 102, targetOrdinal: 1 });
const c1 = node({
  id: 31,
  identityVersionId: 7,
  identityId: 70,
  name: "账号 C 的很长名称用于移动端换行验证",
  targetId: 103,
  targetOrdinal: 2,
  status: "compliance_blocked",
});
const rawItems = [a3, c1, a1, b1, a2];

const packageReadSource = fs.readFileSync(new URL("../src/utils/packageRead.ts", import.meta.url), "utf8");
const packageRead = await moduleFromTypeScript(packageReadSource);

check("N account trees are sorted and preserve real parent/status facts", () => {
  const parsed = packageRead.parsePackageListResponse(
    { items: rawItems, total: rawItems.length, page: 1, page_size: 20 },
    7,
  );
  const trees = packageRead.buildPackageVersionTrees(parsed.items);
  assert.deepEqual(trees.map((tree) => tree.matrix_identity_version_id), [5, 6, 7]);
  assert.deepEqual(trees[0].nodes.map((item) => [item.package.id, item.depth]), [[11, 0], [12, 1], [13, 2]]);
  assert.equal(trees[2].nodes[0].package.status, "compliance_blocked");
  assert.equal(trees[0].nodes[1].package.rewrite_type, "condense");
});

for (const [name, items] of [
  ["duplicate package", [a1, { ...a1 }]],
  ["missing parent", [a1, { ...a2, parent_package_id: 99 }]],
  ["cross identity parent", [a1, { ...a2, matrix_identity_version_id: 6, identity: identity(6, 60, "账号 B") }]],
  ["reverse version", [{ ...a1, version: 2 }, { ...a2, version: 1 }]],
  ["cycle", [{ ...a1, parent_package_id: 12 }, { ...a2, parent_package_id: 11 }]],
  ["multiple roots for one identity", [a1, { ...a2, parent_package_id: null }]],
]) {
  check(`${name} fails closed`, () => {
    assert.throws(() => packageRead.buildPackageVersionTrees(items), /invalid/i);
  });
}

check("cross task and incomplete package pages fail closed", () => {
  assert.throws(
    () => packageRead.parsePackageListResponse(
      { items: [{ ...a1, task_id: 8 }], total: 1, page: 1, page_size: 20 },
      7,
    ),
    /invalid/i,
  );
  assert.throws(
    () => packageRead.parsePackageListResponse(
      { items: [a1], total: 2, page: 1, page_size: 20 },
      7,
    ),
    /invalid/i,
  );
});

const viewSource = fs.readFileSync(new URL("../src/views/content/MatrixDailyTaskView.vue", import.meta.url), "utf8");
const viewFunctions = [
  "clearPackageVersionSelection",
  "acceptPackageList",
  "selectPackageIdentity",
  "loadPackages",
].map((name) => extractFunction(viewSource, name)).join("\n");

async function runListScenario({ result = "ready", late = null, withPrevious = false } = {}) {
  const fullList = { items: rawItems, total: rawItems.length, page: 1, page_size: 20 };
  const harness = `
const fullList = ${JSON.stringify({ items: rawItems, total: rawItems.length, page: 1, page_size: 20 })};
const firstDetail = ${JSON.stringify({ ...a1, content_json: {}, generation_params_json: {}, compliance_json: {}, similarity_json: {}, citation_state: "loaded", citations: [], actual_citation_count: 0 })};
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
const store = { task: { status: "ready" } };
const packages = { value: ${withPrevious ? JSON.stringify({ status: "ready", data: { items: rawItems, total: rawItems.length, page: 1, page_size: 20 }, error: null }) : JSON.stringify({ status: "idle", data: null, error: null })} };
const packageDetail = { value: ${withPrevious ? JSON.stringify({ status: "ready", data: { ...a1, content_json: {}, generation_params_json: {}, compliance_json: {}, similarity_json: {}, citation_state: "loaded", citations: [], actual_citation_count: 0 }, error: null }) : JSON.stringify({ status: "idle", data: null, error: null })} };
const selectedPackageId = { value: ${withPrevious ? 11 : null} };
const selectedIdentityVersionId = { value: ${withPrevious ? 5 : null} };
const packageConfirmation = { value: { status: "idle", error: null } };
const confirmingPackageId = { value: null };
const revisionPreflight = { value: { status: "idle", data: null, error: null } };
const revisionInstruction = { value: "" };
const revisionType = { value: "condense" };
const packageVersionTrees = { get value() { return packages.value.data ? buildPackageVersionTrees(packages.value.data.items) : []; } };
const packageTreeWeak = { get value() { return packages.value.status === "failed" && packages.value.data !== null; } };
function resetRevisionPreflight() { revisionGate.reset(); revisionPreflight.value = { status: "idle", data: null, error: null }; revisionInstruction.value = ""; }
function resetPackageConfirmation() { packageConfirmation.value = { status: "idle", error: null }; confirmingPackageId.value = null; }
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const errorMessage = () => "request failed";
const packageFailureStatus = (status) => status === 401 || status === 403 ? "forbidden" : "failed";
function packageFailure(error, fallback) {
  const status = axios.isAxiosError(error) && packageFailureStatus(error.response?.status) === "forbidden" ? "forbidden" : "failed";
  return { status, data: null, error: fallback };
}
const buildPackageVersionTrees = globalThis.__packageVersionTreeRead.buildPackageVersionTrees;
let resolveRequest;
let rejectRequest;
let mode = ${JSON.stringify(result)};
const listDailyContentPackages = async () => {
  if (mode === "ready") return fullList;
  if (mode === "empty") return { items: [], total: 0, page: 1, page_size: 20 };
  if (mode === "pending") return new Promise((resolve, reject) => { resolveRequest = resolve; rejectRequest = reject; });
  throw { isAxiosError: true, response: mode === "weak" ? undefined : { status: Number(mode) } };
};
${viewFunctions}
let pending = loadPackages();
await Promise.resolve();
const during = { status: packages.value.status, data: packages.value.data };
if (${JSON.stringify(late)} === "account") auth.user = { id: 4 };
if (${JSON.stringify(late)} === "task") taskId.value = 8;
if (mode === "pending") resolveRequest(fullList);
await pending;
const after = {
  packages: packages.value,
  identity: selectedIdentityVersionId.value,
  packageId: selectedPackageId.value,
  detail: packageDetail.value,
};
export function switchTo(value) { selectPackageIdentity({ target: { value: String(value) } }); }
export function weaken() { store.task.status = "failed"; }
export function recover() { store.task.status = "ready"; mode = "ready"; return loadPackages(); }
export function snapshot() { return { packages: packages.value, identity: selectedIdentityVersionId.value, packageId: selectedPackageId.value, detail: packageDetail.value }; }
export default { during, after };
`;
  globalThis.__packageVersionTreeRead = packageRead;
  return moduleFromTypeScript(harness);
}

await checkAsync("loading and empty states do not expose a stale account tree", async () => {
  const ready = await runListScenario({ result: "pending" });
  assert.equal(ready.default.during.status, "loading");
  assert.equal(ready.default.after.packages.status, "ready");
  assert.equal(ready.default.after.identity, 5);
  const empty = await runListScenario({ result: "empty" });
  assert.equal(empty.default.after.packages.status, "empty");
  assert.equal(empty.default.after.identity, null);
});

for (const [status, expected] of [[403, "forbidden"], [500, "failed"]]) {
  await checkAsync(`${status} clears the old account tree and detail`, async () => {
    const result = await runListScenario({ result: String(status), withPrevious: true });
    assert.equal(result.default.after.packages.status, expected);
    assert.equal(result.default.after.packages.data, null);
    assert.equal(result.default.after.identity, null);
    assert.equal(result.default.after.packageId, null);
    assert.equal(result.default.after.detail.data, null);
  });
}

await checkAsync("weak network preserves the account tree and retries safely", async () => {
  const result = await runListScenario({ result: "weak", withPrevious: true });
  assert.equal(result.default.after.packages.status, "failed");
  assert.equal(result.default.after.packages.data.items.length, rawItems.length);
  assert.equal(result.default.after.identity, 5);
  assert.equal(result.default.after.packageId, 11);
  await result.recover();
  assert.equal(result.snapshot().packages.status, "ready");
});

await checkAsync("N account switching clears the old package and weak task state blocks switching", async () => {
  const result = await runListScenario({ result: "ready", withPrevious: true });
  result.switchTo(7);
  assert.equal(result.snapshot().identity, 7);
  assert.equal(result.snapshot().packageId, null);
  assert.equal(result.snapshot().detail.data, null);
  result.weaken();
  result.switchTo(6);
  assert.equal(result.snapshot().identity, 7);
});

for (const late of ["account", "task"]) {
  await checkAsync(`late ${late} list response is discarded`, async () => {
    const result = await runListScenario({ result: "pending", late });
    assert.equal(result.default.after.packages.status, "loading");
    assert.equal(result.default.after.identity, null);
  });
}

console.log(`package-version-tree checks: ${passed} passed`);
