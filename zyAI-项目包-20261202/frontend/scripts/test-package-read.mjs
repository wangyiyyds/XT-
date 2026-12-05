import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "typescript";

const source = fs.readFileSync(new URL("../src/utils/packageRead.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
const api = await import(`data:text/javascript,${encodeURIComponent(js)}`);

const node = {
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

const list = api.parsePackageListResponse({ items: [node], total: 1, page: 1, page_size: 20 }, 7);
assert.equal(list.items[0].citation_state, "not_loaded");
assert.equal(list.items[0].citations, null);
assert.equal(list.items[0].actual_citation_count, null);
assert.throws(() => api.parsePackageListResponse({ items: [{ ...node, task_id: 8 }], total: 1, page: 1, page_size: 20 }, 7), /invalid/i, "cross-task list must fail closed");
assert.throws(() => api.parsePackageListResponse({ items: [{ ...node, parent_package_id: 11 }], total: 1, page: 1, page_size: 20 }, 7), /invalid/i, "self-parent corruption must fail closed");
assert.throws(() => api.parsePackageListResponse({ items: [{ ...node, identity: { ...node.identity, matrix_identity_version_id: 6 } }], total: 1, page: 1, page_size: 20 }, 7), /invalid/i, "node and identity snapshot version mismatch must fail closed");
assert.throws(() => api.parsePackageListResponse({ items: [node], total: 0, page: 1, page_size: 20 }, 7), /invalid/i, "impossible total must fail closed");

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
const detailFixture = {
  ...node,
  content_json: { title: "real package" },
  generation_params_json: {},
  compliance_json: { status: "ready_for_review" },
  similarity_json: {},
  citation_state: "loaded",
  citations: [citation],
  actual_citation_count: 1,
};
const detail = api.parsePackageDetailResponse(detailFixture, 7, 11);
assert.equal(detail.actual_citation_count, 1);
assert.equal(detail.citations[0].source_label, "local source");
assert.throws(() => api.parsePackageDetailResponse({ ...detailFixture, id: 12 }, 7, 11), /invalid/i, "cross-package detail must fail closed");
assert.throws(() => api.parsePackageDetailResponse({ ...detailFixture, citations: "bad" }, 7, 11), /invalid/i, "damaged citations must fail closed");
assert.throws(() => api.parsePackageDetailResponse({ ...detailFixture, actual_citation_count: 0 }, 7, 11), /invalid/i, "citation count mismatch must fail closed");
assert.throws(() => api.parsePackageDetailResponse({ ...detailFixture, citation_state: "not_loaded" }, 7, 11), /invalid/i, "detail may not pretend citations are unloaded");

const gate = api.createPackageRequestGate();
const requestA = gate.begin(1, 7);
const requestB = gate.begin(2, 7);
assert.equal(gate.accepts(requestA, 1, 7), false, "late A response must not enter B state");
assert.equal(gate.accepts(requestB, 2, 7), true, "current B response should be accepted");
gate.reset();
assert.equal(gate.accepts(requestB, 2, 7), false, "route/account reset must invalidate inflight response");
assert.equal(api.packageFailureStatus(401), "forbidden");
assert.equal(api.packageFailureStatus(403), "forbidden");
assert.equal(api.packageFailureStatus(404), "failed");
const retryRequest = gate.begin(2, 7);
assert.equal(gate.accepts(retryRequest, 2, 7), true, "retry must recover with a new current request");

console.log("package-read checks: 19 passed (18 regression + 1 QA counterexample)");
