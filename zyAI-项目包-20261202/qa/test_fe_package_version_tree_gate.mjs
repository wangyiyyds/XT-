import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";


const ROOT = new URL("../", import.meta.url);
const require = createRequire(new URL("../frontend/package.json", import.meta.url));
const ts = require("typescript");
const FROZEN = new Map([
  ["frontend/src/utils/packageRead.ts", "A8F08CDFF1578F3FBD10BED69D6285C868C62524450BC4582CCBBFC208C9AF8F"],
  ["frontend/src/views/content/MatrixDailyTaskView.vue", "34FBD7FE1051784674B85D4DC2CF07294FE31BD77A311362E9C8FEB9A231A8D2"],
  ["frontend/scripts/test-package-version-tree.mjs", "91B8A31D461691E2A4A55DAF706EC7C0520F4D95F2CC9E0D409A849042667FE4"],
  ["frontend/package.json", "6795CF1EF821A5E3DB5912B359D8AF6C84EF4BEF2543514DE75A12060B43C58A"],
  ["frontend/pnpm-lock.yaml", "1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C"],
]);


function read(relative) {
  return fs.readFileSync(new URL(relative, ROOT), "utf8");
}


async function moduleFromTypeScript(source) {
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(js)}`);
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
  targetId,
  targetOrdinal,
  version = 1,
  parentPackageId = null,
  taskId = 71,
  status = "confirmed",
}) {
  return {
    id,
    task_id: taskId,
    target_id: targetId,
    target_ordinal: targetOrdinal,
    matrix_identity_version_id: identityVersionId,
    playbook_version_id: 9,
    parent_package_id: parentPackageId,
    version,
    generation_type: version === 1 ? "original" : "rewrite",
    rewrite_type: version === 1 ? null : "condense",
    status,
    identity: identity(identityVersionId, identityId, `账号 ${identityId}`),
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


for (const [relative, expected] of FROZEN) {
  const actual = crypto.createHash("sha256").update(fs.readFileSync(new URL(relative, ROOT))).digest("hex").toUpperCase();
  assert.equal(actual, expected, `${relative} frozen SHA mismatch`);
}

const packageRead = await moduleFromTypeScript(read("frontend/src/utils/packageRead.ts"));
const roots = [
  node({ id: 101, identityVersionId: 11, identityId: 1, targetId: 201, targetOrdinal: 3 }),
  node({ id: 102, identityVersionId: 12, identityId: 2, targetId: 202, targetOrdinal: 1 }),
  node({ id: 103, identityVersionId: 13, identityId: 3, targetId: 203, targetOrdinal: 2, status: "compliance_blocked" }),
  node({ id: 104, identityVersionId: 14, identityId: 4, targetId: 204, targetOrdinal: 0 }),
];
const child = node({
  id: 111,
  identityVersionId: 11,
  identityId: 1,
  targetId: 201,
  targetOrdinal: 3,
  version: 2,
  parentPackageId: 101,
});

const parsed = packageRead.parsePackageListResponse(
  { items: [child, ...roots], total: 5, page: 1, page_size: 20 },
  71,
);
const trees = packageRead.buildPackageVersionTrees(parsed.items);
assert.deepEqual(trees.map((tree) => tree.matrix_identity_version_id), [14, 12, 13, 11]);
assert.deepEqual(trees[3].nodes.map((item) => [item.package.id, item.depth]), [[101, 0], [111, 1]]);
assert.equal(trees[2].nodes[0].package.status, "compliance_blocked");
for (const item of parsed.items) {
  assert.equal(item.citation_state, "not_loaded");
  assert.equal(item.citations, null);
  assert.equal(item.actual_citation_count, null);
}

for (const invalid of [
  [roots[0], { ...child, parent_package_id: 999 }],
  [roots[0], { ...child, target_id: 999 }],
  [roots[0], { ...child, matrix_identity_version_id: 12, identity: identity(12, 2, "账号 2") }],
  [{ ...roots[0], parent_package_id: 111 }, child],
]) {
  assert.throws(() => packageRead.buildPackageVersionTrees(invalid), packageRead.PackageContractError);
}
for (const response of [
  { items: [roots[0]], total: 2, page: 1, page_size: 20 },
  { items: [roots[0]], total: 1, page: 2, page_size: 20 },
  { items: [{ ...roots[0], task_id: 72 }], total: 1, page: 1, page_size: 20 },
]) {
  assert.throws(() => packageRead.parsePackageListResponse(response, 71), packageRead.PackageContractError);
}

const gate = packageRead.createPackageRequestGate();
const first = gate.begin(1, 71);
assert.equal(gate.accepts(first, 1, 71), true);
assert.equal(gate.accepts(first, 2, 71), false);
assert.equal(gate.accepts(first, 1, 72), false);
const second = gate.begin(1, 71);
assert.equal(gate.accepts(first, 1, 71), false);
assert.equal(gate.accepts(second, 1, 71), true);
gate.reset();
assert.equal(gate.accepts(second, 1, 71), false);

const view = read("frontend/src/views/content/MatrixDailyTaskView.vue");
for (const required of [
  "const previous = packages.value.data",
  "listGate.accepts(token, auth.user.id, taskId.value)",
  "if (axios.isAxiosError(error) && !error.response && previous)",
  "已保留最近一次账号版本树",
  "clearPackageVersionSelection();",
  'status: "forbidden", data: null',
  "部分任务：仅展示服务端已返回的账号和版本",
  "{{ item.package.status }}",
  "package-account-select select",
  "min-height: 44px",
  ".package-row",
  "min-height: 58px",
  "min-width: 0",
  "overflow-wrap: anywhere",
]) {
  assert.ok(view.includes(required), `view missing ${required}`);
}
assert.equal(view.includes("overflow-x: clip"), false);

console.log("QA package-version-tree independent checks passed");
