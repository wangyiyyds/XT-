import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "../frontend/node_modules/typescript/lib/typescript.js";

function moduleFromTypeScript(source) {
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript,${encodeURIComponent(js)}`);
}

function extractFunction(source, name) {
  const start = source.indexOf(`async function ${name}(`);
  assert.notEqual(start, -1, `${name} must exist`);
  const bodyStart = source.indexOf("{", start);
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

const typesSource = fs.readFileSync(
  new URL("../frontend/src/types/contentMarketing.ts", import.meta.url),
  "utf8",
);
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
  check(`HTTP ${String(status)} fails closed as ${expected}`, () => {
    assert.equal(types.packageConfirmationFailureStatus(status), expected);
  });
}

for (const [task, target, status, confirmedAt, expected] of [
  ["partial", "succeeded", "ready_for_review", null, true],
  ["succeeded", "succeeded", "ready_for_review", null, true],
  ["draft", "succeeded", "ready_for_review", null, false],
  ["queued", "succeeded", "ready_for_review", null, false],
  ["running", "succeeded", "ready_for_review", null, false],
  ["failed", "succeeded", "ready_for_review", null, false],
  ["cancelled", "succeeded", "ready_for_review", null, false],
  ["partial", "running", "ready_for_review", null, false],
  ["partial", "succeeded", "confirmed", "2026-08-03T10:20:30Z", false],
  ["partial", "succeeded", "compliance_blocked", null, false],
]) {
  check(`eligibility ${task}/${target}/${status}`, () => {
    assert.equal(
      types.canConfirmMarketingContentPackage(task, target, status, confirmedAt),
      expected,
    );
  });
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
    name_snapshot: "Agent A",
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
  },
  generated_dimensions_state: "not_loaded",
  content_angle: null,
  opening_hook: null,
  tone: null,
  cta: null,
  citation_state: "not_loaded",
  citations: null,
  actual_citation_count: null,
  created_at: "2026-08-03T00:00:00Z",
  confirmed_at: null,
};
const citation = {
  id: 9,
  generation_id: "generation-1",
  knowledge_base_id: 2,
  knowledge_base_revision: 3,
  knowledge_document_id: 4,
  knowledge_chunk_id: 5,
  source_label: "source",
  excerpt: "actual excerpt",
  matched_fragment_count: 2,
  used_fragment_count: 1,
  created_at: "2026-08-03T00:00:00Z",
};
const confirmedDetail = {
  ...packageNode,
  status: "confirmed",
  confirmed_at: "2026-08-03T10:20:30Z",
  content_json: { title: "server package" },
  generation_params_json: {},
  compliance_json: { status: "ready_for_review" },
  similarity_json: {},
  citation_state: "loaded",
  citations: [citation],
  actual_citation_count: 1,
};

const packageReadSource = fs.readFileSync(
  new URL("../frontend/src/utils/packageRead.ts", import.meta.url),
  "utf8",
);
const packageRead = await moduleFromTypeScript(packageReadSource);
let posted;
let responseFixture = confirmedDetail;
globalThis.__qaConfirmHttp = {
  post: async (...args) => {
    posted = args;
    return { data: responseFixture };
  },
};
globalThis.__qaConfirmRead = packageRead;
globalThis.__qaConfirmRevision = { parseRevisionPreflightResponse: () => {} };
const apiSource = fs.readFileSync(
  new URL("../frontend/src/api/contentMarketing.ts", import.meta.url),
  "utf8",
)
  .replace('import { api } from "./client";', "const api = globalThis.__qaConfirmHttp;")
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__qaConfirmRevision;",
  )
  .replace(
    /import \{[^}]*parsePackageDetailResponse[^}]*\} from "\.\.\/utils\/packageRead";/,
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__qaConfirmRead;",
  );
const contentMarketingApi = await moduleFromTypeScript(apiSource);

await checkAsync("confirmation POST body is exactly one empty object", async () => {
  posted = undefined;
  responseFixture = confirmedDetail;
  const result = await contentMarketingApi.confirmDailyContentPackage(7, 11);
  assert.deepEqual(posted, ["/content-marketing/tasks/7/packages/11/confirm", {}]);
  assert.deepEqual(Object.keys(posted[1]), []);
  assert.equal(result.status, "confirmed");
  assert.equal(result.confirmed_at, confirmedDetail.confirmed_at);
});

for (const [name, damaged] of [
  ["wrong task", { ...confirmedDetail, task_id: 8 }],
  ["wrong package", { ...confirmedDetail, id: 12 }],
  ["identity snapshot mismatch", {
    ...confirmedDetail,
    identity: { ...confirmedDetail.identity, matrix_identity_version_id: 6 },
  }],
  ["missing complete detail", { ...confirmedDetail, content_json: undefined }],
  ["citation count mismatch", { ...confirmedDetail, actual_citation_count: 2 }],
  ["not confirmed", { ...confirmedDetail, status: "ready_for_review" }],
  ["missing server time", { ...confirmedDetail, confirmed_at: null }],
]) {
  await checkAsync(`${name} response cannot update confirmation facts`, async () => {
    responseFixture = damaged;
    await assert.rejects(
      () => contentMarketingApi.confirmDailyContentPackage(7, 11),
      /invalid/i,
    );
  });
}

check("request gate rejects A/B, task and reset-late responses", () => {
  const gate = packageRead.createPackageRequestGate();
  const token = gate.begin(3, 7);
  assert.equal(gate.accepts(token, 3, 7), true);
  assert.equal(gate.accepts(token, 4, 7), false);
  assert.equal(gate.accepts(token, 3, 8), false);
  gate.reset();
  assert.equal(gate.accepts(token, 3, 7), false);
});

const viewSource = fs.readFileSync(
  new URL("../frontend/src/views/content/MatrixDailyTaskView.vue", import.meta.url),
  "utf8",
);
const confirmSelectedPackageSource = extractFunction(viewSource, "confirmSelectedPackage");

async function runFailure(status) {
  const harness = `
const auth = { user: { id: 3 } };
const taskId = { value: 7 };
const task = { value: { id: 7, status: "partial" } };
const canConfirmPackage = { value: true };
const selectedPackageId = { value: 11 };
const packageDetail = { value: { status: "ready", data: ${JSON.stringify({
    ...confirmedDetail,
    status: "ready_for_review",
    confirmed_at: null,
  })}, error: null } };
const packages = { value: { status: "ready", data: { items: [${JSON.stringify(packageNode)}] }, error: null } };
const packageConfirmation = { value: { status: "idle", error: null } };
const confirmingPackageId = { value: null };
const detailGate = {
  begin(accountId, currentTaskId) { return { accountId, currentTaskId }; },
  accepts(token, accountId, currentTaskId) {
    return token.accountId === accountId && token.currentTaskId === currentTaskId;
  },
};
const axios = { isAxiosError: (error) => error?.isAxiosError === true };
const errorMessage = () => "server failed";
const packageConfirmationFailureStatus = ${types.packageConfirmationFailureStatus.toString()};
const confirmDailyContentPackage = async () => {
  throw { isAxiosError: true, response: ${status === undefined ? "undefined" : `{ status: ${status} }`} };
};
class PackageContractError extends Error {}
function resetRevisionPreflight() {}
function resetPackageState() { throw new Error("unexpected forbidden clear"); }
${confirmSelectedPackageSource}
await confirmSelectedPackage();
export default { packageDetail, packages, packageConfirmation, confirmingPackageId };
`;
  return (await moduleFromTypeScript(harness)).default;
}

for (const [status, expected] of [[500, "failed"], [undefined, "weak"]]) {
  await checkAsync(`${String(status)} preserves read-only facts and clears pending`, async () => {
    const result = await runFailure(status);
    assert.equal(result.packageDetail.value.data.status, "ready_for_review");
    assert.equal(result.packages.value.data.items[0].status, "ready_for_review");
    assert.equal(result.packageConfirmation.value.status, expected);
    assert.equal(result.confirmingPackageId.value, null);
  });
}

check("view keeps one pending request and rejects late package responses", () => {
  assert.match(viewSource, /confirmingPackageId\.value !== null/);
  assert.match(viewSource, /detailGate\.accepts\(token, auth\.user\.id, taskId\.value\)/);
  assert.match(viewSource, /selectedPackageId\.value !== packageId/);
});
check("401/403 clear authorized content while 500 and weak network do not claim success", () => {
  assert.match(viewSource, /if \(status === "forbidden"\) \{\s*resetPackageState\(\)/s);
  assert.match(viewSource, /failed: errorMessage\(error, "内容包确认失败，请稍后重试。"\)/);
  assert.match(viewSource, /weak: "网络不稳定，当前只读内容包已保留，可安全重试。"/);
  assert.doesNotMatch(viewSource, /确认成功|确认完成|已成功确认/);
});
check("confirmed server state hides confirm and unlocks preflight only with server time", () => {
  assert.match(viewSource, /v-if="canConfirmPackage && packageConfirmation\.status !== 'weak'"/);
  assert.match(viewSource, /packageDetail\.value\.data\.status === "confirmed"/);
  assert.match(viewSource, /&& packageDetail\.value\.data\.confirmed_at/);
  assert.match(viewSource, /resetPackageConfirmation\(\);[\s\S]*loadPackageDetail/);
});

console.log(`QA package-confirm checks: ${passed} passed`);
