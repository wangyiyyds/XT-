# Matrix Daily Final Local E2E Plan

> **For agentic workers:** Execute inline under `LOCK-AI-101-QA`; do not dispatch subagents because the QA evidence directory and isolated SQLite are one shared state boundary.

**Goal:** Verify one local HTTP-level A/B journey from task creation through package read, confirmation, revision preflight, trusted revision persistence, and video-handoff intent without reaching production, real accounts, models, billing, deployment, upload, or publishing.

**Architecture:** Use the frozen FastAPI application through its in-process ASGI transport and a SQLite database located under `qa`. Treat service-only persistence as separate evidence, never as an HTTP E2E step. Reuse existing frontend contract and responsive evidence only after the backend HTTP chain is complete.

**Tech Stack:** Python 3.12.10, pytest 8.3.5, FastAPI ASGI transport, SQLAlchemy async SQLite, existing Node/Vue QA gates.

## Global Constraints

- Write only under `ai-content-marketing-platform/qa`; all business directories are read-only.
- Do not use or delete `backend/.local/test.db` or the retained revision-persistence QA copy.
- Do not start an external service or contact production/PostgreSQL, paid models, billing, deployment, upload, or publishing.
- A missing HTTP revision-persistence route is a single BE-CORE `REVISE`, not an invitation to fake the E2E with a service call.

### Task 1: Freeze and route audit

**Files:**
- Read: `backend/app/api/routes/content_marketing.py`
- Read: `backend/app/schemas.py`
- Read: `backend/app/services/content_daily_tasks.py`
- Read: `frontend/src/api/contentMarketing.ts`
- Modify: `qa/NEXT_TEST_VERSION_GATES_20260803.md`
- Modify: `qa/TRACEABILITY_MATRIX.md`

- [x] Enumerate the frozen HTTP routes for create, queue/retry, package read, confirm, revision preflight, revision persistence, and video handoff.
- [x] Verify that revision persistence has an authenticated HTTP request/response contract rather than only `persist_owned_daily_content_revision_result(...)`.
- [x] Preserve the first-round API-versus-service gap evidence; after BE-CORE Review, verify the new runtime `POST /revisions` route and six frozen SHA values.

### Task 2: Minimal executable HTTP boundary check

**Files:**
- Create only if the full route exists: `qa/test_matrix_daily_e2e.py`
- Otherwise create: `qa/test_matrix_daily_e2e_contract_gap.py`

- [x] Add a deterministic gap assertion for the required route and HTTP method.
- [x] Add final E2E assertions that unauthenticated and A/B-crossed requests fail closed before any child package write.
- [x] Preserve the gap test without executing it after the leader accepted an independent runtime route-table reproduction and canceled duplicate work.

### Task 3: Evidence and decision

**Files:**
- Create: `qa/evidence/TKT-AI-101-E2E/manifest.json`
- Create: `qa/REVIEW_MATRIX_DAILY_E2E.md`
- Modify: `qa/TRACEABILITY_MATRIX.md`
- Modify: `qa/NEXT_TEST_VERSION_GATES_20260803.md`

- [x] Record frozen SHA256 values, commands, expected/actual results, isolated-database path, and default-database timestamp.
- [x] Execute the now-complete HTTP chain plus A/B, idempotency/unknown-result, compliance, zero-residue, frontend state, and 375/390/428 checks.
- [x] Since the route is absent, set the final gate to `REVISE` with the sole change: expose the already-approved trusted persistence service through an authenticated, strict, idempotent BE-CORE endpoint.
- [x] Keep all unexecuted downstream checks explicit; do not mark them passed.
