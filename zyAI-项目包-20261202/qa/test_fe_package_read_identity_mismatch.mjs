import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "../frontend/node_modules/typescript/lib/typescript.js";

const source = fs.readFileSync(
  new URL("../frontend/src/utils/packageRead.ts", import.meta.url),
  "utf8",
);
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
}).outputText;
const { parsePackageDetailResponse, parsePackageListResponse } = await import(
  `data:text/javascript,${encodeURIComponent(js)}`
);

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
    matrix_identity_version_id: 6,
    matrix_identity_id: 4,
    version: 2,
    name_snapshot: "wrong identity snapshot",
    platform: "wechat",
    profile: {
      positioning: null,
      persona: null,
      tone: null,
      audience: null,
      columns: null,
      ctas: null,
    },
    account: {
      platform_nickname: "wrong account",
      platform_avatar: null,
      status: "active",
    },
    created_at: "2026-08-03T00:00:00Z",
  },
  generated_dimensions_state: "not_loaded",
  content_angle: null,
  opening_hook: null,
  tone: null,
  cta: null,
  created_at: "2026-08-03T00:00:00Z",
  confirmed_at: null,
};

assert.throws(
  () => parsePackageListResponse({ items: [node], total: 1, page: 1, page_size: 20 }, 7),
  /invalid/i,
  "list identity mismatch must fail closed",
);

assert.throws(
  () => parsePackageDetailResponse({
    ...node,
    content_json: {},
    generation_params_json: {},
    compliance_json: {},
    similarity_json: {},
    citation_state: "loaded",
    citations: [],
    actual_citation_count: 0,
  }, 7, 11),
  /invalid/i,
  "detail identity mismatch must fail closed",
);

console.log("package-read list/detail identity mismatch: 2 rejected");
