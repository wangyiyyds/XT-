import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "../frontend/node_modules/typescript/lib/typescript.js";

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

const typeSource = fs.readFileSync(
  new URL("../frontend/src/types/contentMarketing.ts", import.meta.url),
  "utf8",
);
const typeJs = ts.transpileModule(typeSource, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
}).outputText;
const contract = await import(`data:text/javascript,${encodeURIComponent(typeJs)}`);

const viewSource = fs.readFileSync(
  new URL("../frontend/src/views/content/MatrixDailyTaskView.vue", import.meta.url),
  "utf8",
);
const submitSource = extractAsyncFunction(viewSource, "submitRevisionPreflight");
const oldInstruction = "Previously visible instruction";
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
  instruction: "Normalized instruction",
  generation_type: "rewrite",
  proposed_status: "draft",
};

async function runFailure(httpStatus) {
  const statusLiteral = httpStatus === undefined ? "undefined" : String(httpStatus);
  const harness = `
const packageDetail = { value: { data: { id: 11, matrix_identity_version_id: 5, playbook_version_id: 2 } } };
const auth = { user: { id: 3 } };
const task = { value: { id: 7 } };
const taskId = { value: 7 };
const canPreflightRevision = { value: true };
const revisionInstruction = { value: ${JSON.stringify(oldInstruction)} };
const revisionType = { value: "stronger_hook" };
const selectedPackageId = { value: 11 };
const previous = ${JSON.stringify(response)};
const revisionPreflight = { value: { status: "passed", data: previous, error: null } };
const revisionGate = { begin: () => 1, accepts: () => true };
const preflightDailyContentRevision = async () => { throw { response: ${httpStatus === undefined ? "undefined" : `{ status: ${statusLiteral} }`} }; };
const axios = { isAxiosError: () => true };
class RevisionPreflightContractError extends Error {}
const revisionPreflightFailureStatus = ${contract.revisionPreflightFailureStatus.toString()};
const errorMessage = () => "failed";
${submitSource}
await submitRevisionPreflight();
export default { instruction: revisionInstruction.value, ...revisionPreflight.value };
`;
  const js = ts.transpileModule(harness, {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return (await import(`data:text/javascript,${encodeURIComponent(js)}#${String(httpStatus)}`)).default;
}

for (const [httpStatus, expectedStatus] of [
  [403, "forbidden"],
  [404, "not_found"],
  [409, "conflict"],
  [422, "invalid"],
  [500, "failed"],
]) {
  const result = await runFailure(httpStatus);
  assert.equal(result.status, expectedStatus);
  assert.equal(result.data, null, `${httpStatus} must clear the prior summary`);
  assert.equal(result.instruction, httpStatus === 403 ? "" : oldInstruction);
}

const weak = await runFailure(undefined);
assert.equal(weak.status, "weak");
assert.equal(weak.instruction, oldInstruction);
assert.deepEqual(weak.data, response);

console.log("QA revision-preflight state checks: 6 passed");
