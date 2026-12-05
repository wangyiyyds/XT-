import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "typescript";

const source = fs.readFileSync(new URL("../src/types/contentMarketing.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
const api = await import(`data:text/javascript,${encodeURIComponent(js)}`);

let passed = 0;
function check(name, run) {
  run();
  passed += 1;
}

const expected = {
  taskId: 7,
  packageId: 11,
  matrixIdentityVersionId: 5,
  playbookVersionId: 2,
  revisionType: "stronger_hook",
  instruction: "  Lead with the verified fact.  ",
};
const response = {
  validation_state: "preflight_passed",
  persisted: false,
  queued: false,
  generated: false,
  child_package_id: null,
  parent_package_id: 11,
  task_id: 7,
  matrix_identity_version_id: 5,
  playbook_version_id: 2,
  revision_type: "stronger_hook",
  instruction: "Lead with the verified fact.",
  generation_type: "rewrite",
  proposed_status: "draft",
};

check("valid response preserves only the zero-side-effect preflight fact", () => {
  assert.deepEqual(api.parseRevisionPreflightResponse(response, expected), response);
});
check("repeat preflight replaces with the same fact instead of inventing a child", () => {
  assert.deepEqual(
    api.parseRevisionPreflightResponse(response, expected),
    api.parseRevisionPreflightResponse(response, expected),
  );
});

for (const [field, invalid] of [
  ["validation_state", "queued"],
  ["persisted", true],
  ["queued", true],
  ["generated", true],
  ["child_package_id", 99],
  ["generation_type", "original"],
  ["proposed_status", "confirmed"],
]) {
  check(`${field} must keep the frozen preflight value`, () => {
    assert.throws(
      () => api.parseRevisionPreflightResponse({ ...response, [field]: invalid }, expected),
      /invalid/i,
    );
  });
}

for (const [field, invalid] of [
  ["parent_package_id", 12],
  ["task_id", 8],
  ["matrix_identity_version_id", 6],
  ["playbook_version_id", 3],
  ["revision_type", "refresh"],
  ["instruction", "Different instruction"],
]) {
  check(`${field} mismatch must fail closed`, () => {
    assert.throws(
      () => api.parseRevisionPreflightResponse({ ...response, [field]: invalid }, expected),
      /invalid/i,
    );
  });
}

check("extra response fields must fail closed", () => {
  assert.throws(
    () => api.parseRevisionPreflightResponse({ ...response, persisted_at: "2026-08-03" }, expected),
    /invalid/i,
  );
});
check("boolean identifiers must fail closed", () => {
  assert.throws(
    () => api.parseRevisionPreflightResponse({ ...response, task_id: true }, { ...expected, taskId: true }),
    /invalid/i,
  );
});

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
    assert.equal(api.revisionPreflightFailureStatus(status), state);
  });
}

function extractAsyncFunction(sourceText, name) {
  const start = sourceText.indexOf(`async function ${name}(`);
  assert.notEqual(start, -1, `${name} must exist`);
  const bodyStart = sourceText.indexOf("{", start);
  let depth = 0;
  for (let index = bodyStart; index < sourceText.length; index += 1) {
    if (sourceText[index] === "{") depth += 1;
    if (sourceText[index] === "}") depth -= 1;
    if (depth === 0) return sourceText.slice(start, index + 1);
  }
  throw new Error(`${name} body is incomplete`);
}

const viewSource = fs.readFileSync(new URL("../src/views/content/MatrixDailyTaskView.vue", import.meta.url), "utf8");
const submitRevisionPreflightSource = extractAsyncFunction(viewSource, "submitRevisionPreflight");
const forbiddenHarness = `
const oldInstruction = "Previously visible instruction";
const packageDetail = { value: { data: { id: 11, matrix_identity_version_id: 5, playbook_version_id: 2 } } };
const auth = { user: { id: 3 } };
const task = { value: { id: 7 } };
const taskId = { value: 7 };
const canPreflightRevision = { value: true };
const revisionInstruction = { value: oldInstruction };
const revisionType = { value: "stronger_hook" };
const selectedPackageId = { value: 11 };
const previous = { ...${JSON.stringify(response)}, instruction: oldInstruction };
const revisionPreflight = { value: { status: "passed", data: previous, error: null } };
const revisionGate = { begin: () => 1, accepts: () => true };
const preflightDailyContentRevision = async () => { throw { response: { status: 403 } }; };
const axios = { isAxiosError: () => true };
class RevisionPreflightContractError extends Error {}
const revisionPreflightFailureStatus = () => "forbidden";
const errorMessage = () => "failed";
${submitRevisionPreflightSource}
await submitRevisionPreflight();
export default {
  instruction: revisionInstruction.value,
  status: revisionPreflight.value.status,
  data: revisionPreflight.value.data,
  visibleOldContent: [revisionInstruction.value, revisionPreflight.value.data?.instruction]
    .filter(Boolean)
    .includes(oldInstruction),
};
`;
const forbiddenJs = ts.transpileModule(forbiddenHarness, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText;
const forbiddenResult = (await import(`data:text/javascript,${encodeURIComponent(forbiddenJs)}`)).default;
check("403 clears the instruction and prior summary instead of leaving old content visible", () => {
  assert.equal(forbiddenResult.status, "forbidden");
  assert.equal(forbiddenResult.instruction, "");
  assert.equal(forbiddenResult.data, null);
  assert.equal(forbiddenResult.visibleOldContent, false);
});

const apiSource = fs.readFileSync(new URL("../src/api/contentMarketing.ts", import.meta.url), "utf8")
  .replace('import { api } from "./client";', "const api = globalThis.__revisionPreflightHttp;")
  .replace(
    'import { parsePackageDetailResponse, parsePackageListResponse } from "../utils/packageRead";',
    "const { parsePackageDetailResponse, parsePackageListResponse } = globalThis.__packageReadParsers;",
  )
  .replace(
    'import { parseRevisionPreflightResponse } from "../types/contentMarketing";',
    "const { parseRevisionPreflightResponse } = globalThis.__revisionPreflightParser;",
  );
let posted = null;
globalThis.__revisionPreflightHttp = {
  post: async (url, body) => {
    posted = { url, body };
    return { data: response };
  },
};
globalThis.__packageReadParsers = {
  parsePackageDetailResponse: () => {},
  parsePackageListResponse: () => {},
};
globalThis.__revisionPreflightParser = {
  parseRevisionPreflightResponse: api.parseRevisionPreflightResponse,
};
const apiJs = ts.transpileModule(apiSource, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
const contentMarketingApi = await import(`data:text/javascript,${encodeURIComponent(apiJs)}`);
const apiResult = await contentMarketingApi.preflightDailyContentRevision(
  7,
  11,
  5,
  2,
  { revision_type: "stronger_hook", instruction: "  Lead with the verified fact.  " },
);
assert.deepEqual(posted, {
  url: "/content-marketing/tasks/7/packages/11/revision-preflight",
  body: { revision_type: "stronger_hook", instruction: "  Lead with the verified fact.  " },
});
assert.deepEqual(apiResult, response);
passed += 1;

console.log(`revision-preflight checks: ${passed} passed`);
