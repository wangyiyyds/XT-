# Frontend Script Draft Handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:test-driven-development while implementing this plan task-by-task. This workspace is not a valid Git repository, so use the registered directory lock and frozen SHA evidence instead of worktrees or commits.

**Goal:** Connect a confirmed matrix content package to the verified backend Script draft handoff, then route only server-verified draft Scripts to editing and confirmed Scripts to video creation.

**Architecture:** Add one strict frontend response contract and one API wrapper around the frozen `POST /content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff` endpoint. `MatrixDailyTaskView.vue` owns the request state, preserved idempotency intent, late-response rejection, fail-closed rendering, and navigation; no router, backend, model, migration, billing, queue, or publishing changes are needed.

**Tech Stack:** Vue 3, TypeScript, Vue Router 4, Axios, Pinia, Vant, existing `idempotencyIntent` and `packageRead` utilities, Node assertion tests.

## Global Constraints

- Write only the four files listed below; all backend, design, QA, router, deployment, database, provider, billing, queue, and publishing files are read-only.
- The request body is exactly `{}` and must carry a non-empty `Idempotency-Key`; unknown-result retries reuse the same stored key.
- Treat every response field as untrusted. A response is usable only when it has exactly the frozen 13 keys and matches current task, package, package version, topic, matrix identity, status, and state invariants.
- The frozen response intentionally has no `account_id` or `agent_id`. Account continuity is checked only by the authenticated request gate before and after the call; do not invent a fourteenth response field or request field.
- `script_draft_ready` requires `script_status="draft"` and `requires_script_plan=true`; navigate only to `/content/scripts/{script_id}/edit`.
- `script_confirmed_ready` requires `script_status="confirmed"` and `requires_script_plan=false`; navigate only to `/content/scripts/{script_id}/video`.
- Both states require `persisted=true`, `video_task_created=false`, `queued=false`, and `generated=false`; no frontend success text may imply video creation, model execution, charging, queuing, publishing, or deployment.
- 401/403 clear authorized package state; 404/409/422 and contract mismatch never navigate; network/5xx keep the same idempotency intent for an explicit retry.
- Ignore a late response after account, task, package selection, package version, or matrix identity changes.
- The active button and every retry action have a minimum 44px hit target and remain usable without horizontal overflow at 375px, 390px, and 428px.

---

## File Structure

- Modify `frontend/src/types/contentMarketing.ts`: define the strict handoff response, expectation, parser, failure status, and contract error.
- Modify `frontend/src/api/contentMarketing.ts`: add the typed POST wrapper that sends `{}` plus the idempotency header and invokes the strict parser.
- Modify `frontend/src/views/content/MatrixDailyTaskView.vue`: own the request state, idempotency lifecycle, current-request gate, notices, and verified navigation.
- Create `frontend/scripts/test-script-draft-handoff.mjs`: independently exercise contract, request, stale response, retries, navigation, copy, and responsive/static guards.

### Task 1: Strict script handoff contract

**Files:**
- Modify: `frontend/src/types/contentMarketing.ts`
- Create/Test: `frontend/scripts/test-script-draft-handoff.mjs`

**Interfaces:**
- Consumes: frozen backend response fields `handoff_state`, `persisted`, `requires_script_plan`, `video_task_created`, `queued`, `generated`, `package_id`, `package_version`, `task_id`, `topic_id`, `matrix_identity_version_id`, `script_id`, `script_status`.
- Produces: `MarketingContentScriptDraftHandoffResponse`, `ScriptDraftHandoffExpectation`, `ScriptDraftHandoffContractError`, `parseScriptDraftHandoffResponse(value, expected)`, and `scriptDraftHandoffFailureStatus(status)`.

- [ ] **Step 1: Write failing contract tests**

  Add table-driven assertions for the two exact valid responses and rejection of: missing/extra keys; zero, negative, fractional, string, or mismatched IDs; wrong package version/task/topic/identity; illegal state/status/requires combinations; and any `persisted/video_task_created/queued/generated` side-effect flag mismatch.

- [ ] **Step 2: Run the contract test and confirm RED**

  Run: `node scripts/test-script-draft-handoff.mjs`

  Expected: non-zero exit because `parseScriptDraftHandoffResponse` and its types do not exist.

- [ ] **Step 3: Implement the minimal strict parser**

  Define the response exactly as:

  ```ts
  export interface MarketingContentScriptDraftHandoffResponse {
    handoff_state: "script_draft_ready" | "script_confirmed_ready";
    persisted: true;
    requires_script_plan: boolean;
    video_task_created: false;
    queued: false;
    generated: false;
    package_id: number;
    package_version: number;
    task_id: number;
    topic_id: number;
    matrix_identity_version_id: number;
    script_id: number;
    script_status: "draft" | "confirmed";
  }
  ```

  The expectation contains `taskId`, `packageId`, `packageVersion`, `topicId`, and `matrixIdentityVersionId`. The parser must require exactly the 13 response keys, positive integer IDs, positive package version, exact expectation matches, fixed false/true side-effect facts, and the two allowed state triples. The authenticated account ID is not a response field and remains exclusively in the view's request gate. `scriptDraftHandoffFailureStatus` maps 401/403 to `forbidden`, 404 to `not_found`, 409 to `conflict`, 422 to `invalid`, undefined to `weak`, and other responses to `failed`.

- [ ] **Step 4: Run the contract test and confirm GREEN**

  Run: `node scripts/test-script-draft-handoff.mjs`

  Expected: all contract cases pass; later API/view assertions may still fail.

### Task 2: Typed API request with preserved idempotency

**Files:**
- Modify: `frontend/src/api/contentMarketing.ts`
- Test: `frontend/scripts/test-script-draft-handoff.mjs`

**Interfaces:**
- Consumes: `parseScriptDraftHandoffResponse`, `ScriptDraftHandoffExpectation`, existing `idempotencyHeaders`.
- Produces: `createDailyContentScriptDraftHandoff(taskId, packageDetail, topicId, idempotencyKey): Promise<MarketingContentScriptDraftHandoffResponse>`.

- [ ] **Step 1: Add failing API-shape assertions**

  Assert the wrapper rejects an empty key, posts exactly `{}` to `/content-marketing/tasks/7/packages/11/script-draft-handoff`, sends the exact key in `Idempotency-Key`, and validates the response against task `7`, package `11`, the package's current version and identity, and topic `3`.

- [ ] **Step 2: Run and confirm RED**

  Run: `node scripts/test-script-draft-handoff.mjs`

  Expected: failure because the wrapper is absent.

- [ ] **Step 3: Add the minimal wrapper**

  Use the existing Axios client and `idempotencyHeaders`; do not add an endpoint-specific client, dependency, router, or storage utility. Pass the current confirmed package detail and task topic ID into the parser expectation.

- [ ] **Step 4: Run and confirm GREEN**

  Run: `node scripts/test-script-draft-handoff.mjs`

  Expected: contract and API assertions pass.

### Task 3: Gate05 request state and verified navigation

**Files:**
- Modify: `frontend/src/views/content/MatrixDailyTaskView.vue`
- Test: `frontend/scripts/test-script-draft-handoff.mjs`

**Interfaces:**
- Consumes: authenticated account ID, current `task.topic_id`, confirmed package detail, `createPackageRequestGate`, `getIdempotencyIntent`, `clearIdempotencyIntent`, the Task 2 API wrapper, and existing routes `/content/scripts/:id/edit` and `/content/scripts/:id/video`.
- Produces: one `scriptHandoff` state with `idle | loading | draft_ready | confirmed_ready | forbidden | not_found | conflict | invalid | weak | failed`, `submitScriptDraftHandoff()`, and deterministic navigation based only on the parsed response.

- [ ] **Step 1: Add failing view assertions**

  The test must prove:

  - the action is visible only for a selected package whose server detail is `confirmed` with `confirmed_at`, completed target, and a `partial|succeeded` task;
  - the first click stores action `package-script-draft:{taskId}:{packageId}` with fingerprint `[taskId, packageId, packageVersion, topicId, matrixIdentityVersionId]` and disables duplicate submission;
  - draft response routes once to `/content/scripts/{script_id}/edit` and never to video;
  - confirmed response routes once to `/content/scripts/{script_id}/video`;
  - contract mismatch, 404, 409, 422, stale account/task/package/version/identity response, and unauthorized state route zero times;
  - network/5xx retains the same intent key and labels retry as `使用同一请求键重试`; success clears it;
  - reset/select/load/logout paths clear displayed handoff facts and invalidate late responses;
  - page copy states that the handoff creates or reuses a Script but does not create a VideoTask, call a model, charge, queue, publish, or deploy;
  - button/retry minimum height is 44px and no new fixed/absolute overlay or minimum width can cause overflow at 375/390/428.

- [ ] **Step 2: Run and confirm RED**

  Run: `node scripts/test-script-draft-handoff.mjs`

  Expected: view assertions fail because request state and action do not exist.

- [ ] **Step 3: Implement the minimal state and navigation**

  Import `useRouter` and create a router instance; do not change `frontend/src/router/index.ts`. Use a dedicated `createPackageRequestGate` token and re-check authenticated account, task ID, selected package ID, version, topic ID, and matrix identity before accepting the response. Clear authorization state on 401/403; preserve the selected confirmed detail on weak/5xx; render fail-closed notices for all other failures. Button labels are `进入分镜准备` before success, `继续编辑分镜` for verified draft state, and `进入视频制作` only for verified confirmed state.

- [ ] **Step 4: Run the full frontend gate**

  Run in order:

  ```powershell
  node scripts/test-script-draft-handoff.mjs
  pnpm run typecheck
  pnpm run build
  node scripts/test-package-revision-execute.mjs
  node scripts/test-package-confirm.mjs
  node scripts/test-package-revision-preflight.mjs
  node scripts/test-package-read.mjs
  node scripts/test-idempotency-intent.mjs
  ```

  Expected: every command exits 0; production build reports transformed modules and creates only local build output, with no upload or deployment.

- [ ] **Step 5: Freeze evidence instead of committing**

  Report the four changed-file SHA256 values, RED cause/result, GREEN counts, typecheck/build results, 375/390/428 evidence, untouched-file confirmation, and risks. Stop in `Review`; do not modify `Tickets.md`, backend, design, QA, router, production, database, provider, billing, queue, or publishing files.

## Self-Review

- Spec coverage: strict server facts, idempotency/retry, stale response rejection, A/B authorization clearing, draft versus confirmed routing, zero video/model/queue/billing/publish side effects, responsive/accessibility, regression, and build evidence all map to explicit tasks.
- Placeholder scan: no deferred implementation markers or undefined later work remain.
- Type consistency: Task 2 consumes the exact Task 1 response and expectation; Task 3 consumes the exact Task 2 function and existing route paths.
