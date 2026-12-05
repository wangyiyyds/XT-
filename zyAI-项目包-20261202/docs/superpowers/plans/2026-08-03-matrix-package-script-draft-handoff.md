# Confirmed Matrix Package → Script Draft Handoff Implementation Plan

> **For BE-CORE:** Execute this plan gate by gate. Stop and report one concrete blocker if an existing invariant makes a step unsafe; do not widen the lock on your own.

**Goal:** Persist a confirmed matrix content package into the existing script-planning chain as one server-owned, traceable **draft** ScriptPlan, without inventing factual content or creating a VideoTask.

**Architecture:** Reuse the existing `MarketingContentPackage.script_id`, `Conversation`, `Script`, `ScriptPlan`, and `IdempotencyAction.CONVERT_TO_SCRIPT`. The authenticated POST loads and validates frozen package/task/identity/citation facts, deterministically maps the exact title and body sections into a draft ScriptPlan, links the package to that Script with a compare-and-set, and returns an explicit draft/confirmed handoff state. No model, migration, dependency, queue, billing, deployment, or publishing path is added.

**Tech Stack:** FastAPI, SQLAlchemy async sessions, Pydantic v2, pytest, Ruff. The workspace is not a Git repository, so this plan has verification checkpoints instead of commit steps.

---

## Locked files

- Modify: `backend/app/schemas.py`
- Modify: `backend/app/services/content_daily_tasks.py`
- Modify: `backend/app/api/routes/content_marketing.py`
- Modify: `backend/tests/test_content_daily_tasks.py`
- Create: `backend/app/services/matrix_script_draft_handoff.py`
- Create: `backend/tests/test_matrix_script_draft_handoff.py`
- Read only: `backend/app/models.py`, `backend/app/api/routes/scripts.py`, `backend/app/api/routes/video_tasks.py`, `backend/app/services/matrix_video_handoff.py`, `backend/app/services/content_marketing_contract.py`
- Forbidden: `backend/.local/test.db`, migrations, frontend, design, QA, model providers, production, paid calls, deployment, upload, and real publishing.

## Frozen contract

- Endpoint: authenticated `POST /api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff`.
- Request body: no client business fields; require `Idempotency-Key`.
- Preconditions: owned task/package/identity; completed target; confirmed package with timestamp; valid parent chain; valid frozen actual-citation chain; positive topic; supported identity platform (`douyin`, `kuaishou`, `wechat`).
- Output states:
  - newly or previously linked draft: `script_draft_ready`, `persisted=true`, `requires_script_plan=true`;
  - previously linked, server-verified confirmed script: `script_confirmed_ready`, `persisted=true`, `requires_script_plan=false`.
- Always return the server-owned `package_id`, package `version`, `task_id`, `topic_id`, `matrix_identity_version_id`, `script_id`, and `script_status`. Always state `video_task_created=false`, `queued=false`, `generated=false`.
- A new draft must preserve the frozen title exactly and copy each body section exactly once as scene narration. `text_overlay` stays empty. `visual_description` and `bgm_suggestion` must be explicit “待补充/待选择” placeholders, never factual claims. Platform comes from the frozen identity snapshot. Scene durations are deterministic, total 15–180 seconds, and pass `ScriptPlan` validation. Hashtags stay empty unless already present in a future frozen contract; do not infer them now.
- `package.script_id` is the trace anchor. Reverse lookup from Script to package must resolve one owned package/version/identity/citation chain. Do not add duplicate trace tables or fields.
- Existing script links are never trusted by ID alone: verify agent, topic, ScriptPlan shape, status, and reverse package link. Corrupt or cross-agent links fail closed.
- Same key/same request and different keys racing on the same package must converge on one linked Script with no orphan Script or Conversation. Same key/different request must return the stable idempotency conflict.
- This gate creates no VideoTask and never calls a model/provider, queue, billing, deployment, upload, or publishing code.

### Task 1: Pure draft-plan mapping — RED then GREEN

**Files:**
- Create: `backend/tests/test_matrix_script_draft_handoff.py`
- Create: `backend/app/services/matrix_script_draft_handoff.py`

1. Write failing pure tests for exact title/narration preservation, platform derivation, deterministic valid duration, explicit placeholders, and forbidden client fields.
2. Add fail-closed tests for missing topic, unsupported platform, empty/oversized content, unconfirmed package, invalid parent chain, and an existing script link that has not been server-verified.
3. Run only the new test file and record the expected RED cause.
4. Implement the smallest pure mapper/validator by reusing `ScriptPlan`; do not duplicate the full package validator if the existing validated handoff intent can be called safely.
5. Re-run the new test file until GREEN, then run Ruff and format check on the two files.

### Task 2: Transactional, idempotent persistence — RED then GREEN

**Files:**
- Modify: `backend/app/services/content_daily_tasks.py`
- Modify: `backend/tests/test_content_daily_tasks.py`
- Modify: `backend/app/services/matrix_script_draft_handoff.py`

1. Add failing service tests for first creation, same-key replay, different-key convergence, A/B isolation, cross-task/package rejection, corrupt link rejection, and transaction rollback.
2. Reuse `IdempotencyAction.CONVERT_TO_SCRIPT` and the existing content idempotency record; do not add an enum value or migration.
3. In one controlled transaction, create an owned Conversation and draft Script, then conditionally link `MarketingContentPackage.script_id` only while it is null. If the compare-and-set loses, remove the local draft/conversation and return the verified winner; no orphan rows may remain.
4. If `script_id` already exists, verify the linked Script and return it without creating or mutating anything. A confirmed linked Script may return `script_confirmed_ready`; a draft stays `script_draft_ready`.
5. Validate the package’s frozen evidence/citation chain using existing server loaders before persistence. Do not trust request fields or copied fixture facts.
6. Re-run the focused service tests and record row counts for package, conversation, script, video task, and idempotency records.

### Task 3: Authenticated HTTP contract — RED then GREEN

**Files:**
- Modify: `backend/app/schemas.py`
- Modify: `backend/app/api/routes/content_marketing.py`
- Modify: `backend/tests/test_content_daily_tasks.py`

1. Add a strict response schema for the two handoff states and explicit zero-video side effects.
2. Add failing HTTP tests for 401, 404 ownership hiding, 409 invalid state/corrupt facts/idempotency conflict, forbidden body fields, successful draft creation, same-key replay, and existing confirmed-script return.
3. Add the POST route as a thin adapter to the service. Derive agent identity only from `CurrentAgent`; do not accept `agent_id`, `topic_id`, `script_id`, platform, status, or publication fields from the client.
4. Re-run the focused HTTP tests and confirm response fields match persisted server facts.

### Task 4: Regression and evidence checkpoint

**Files:** all six locked files only.

1. Run the two focused handoff test groups in a new isolated temporary test root; never read or touch `backend/.local/test.db`.
2. Run the relevant content-daily task regression and existing read-only video-handoff intent tests.
3. Run the current isolated backend full pytest only after confirming no parallel backend pytest is using the same runtime database.
4. Run Ruff and format checks for all six locked files.
5. Report exact SHA256 values, commands, exit codes, pass counts, row-count evidence, and untested risks using `MESSAGE_TO_LEADER`.
6. Stop in `Review`. Do not modify frontend or ask it to consume this endpoint until project-manager and independent-QA approval.

## Acceptance decision

`APPROVE` only if one confirmed package converges to exactly one owned, traceable Script; the new Script is explicitly `draft`; title/body are preserved without factual invention; corrupt/cross-agent/racing requests fail safely; VideoTask/model/queue/billing/publish side effects remain zero; all locked-file tests and checks pass in an isolated runtime. Otherwise return one reproducible `REVISE` item.
