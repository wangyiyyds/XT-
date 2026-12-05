# TKT-AI-101-QA Frozen Double-Gate Review Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to execute this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Independently decide BE-CORE video-handoff read API, FE package version tree, and BE-GEN trusted typed-revision result as three separate frozen gates.

**Architecture:** Business files remain read-only. Gate A uses the frozen backend implementation plus an independent QA test against the local ASGI app and one-time SQLite test database. Gate B uses frozen frontend sources, owner regression entries, an independent Node contract/state test, and QA-only 375/390/428 evidence. Gate C imports the frozen BE-GEN pure service into an independent QA test and proves trusted structure/citation/compliance facts without database, API, model, metering or publishing paths. Each gate receives its own report and matrix status.

**Tech Stack:** CPython 3.12 virtual environment, pytest/FastAPI/SQLAlchemy/SQLite, Node.js, Vue 3/TypeScript/Vite, QA-only Markdown/JSON/screenshots.

## Global Constraints

- Only `ai-content-marketing-platform/qa` may be edited; backend and frontend are read-only.
- `backend/.local/test.db` may be used only after confirming no other recent pytest process; do not stop unrelated processes.
- Do not install dependencies, deploy, connect production, call real or paid models/services, meter, upload, or publish.
- Gate A, Gate B and Gate C must each receive `APPROVE` or one unique `REVISE`; one result must not hide another.
- The workspace is not a valid Git repository; AGENTS.md requires directory locks instead of worktrees or branches.

---

### Task 1: Freeze and runtime isolation

**Files:**
- Read: `Tickets.md`
- Read: the four Gate A backend files and three Gate B frontend files
- Read: `backend/uv.lock`, `frontend/package.json`, `frontend/pnpm-lock.yaml`

- [ ] **Step 1:** Confirm `LOCK-AI-101-QA` is active and `LOCK-AI-101-TEST-DB` is released with QA as the only authorized current user.
- [ ] **Step 2:** Confirm no Python/pytest process started in the current review window.
- [ ] **Step 3:** Compute full SHA256 values and stop the affected gate if any frozen prefix/suffix does not match.

### Task 2: Gate A independent backend verification

**Files:**
- Create: `qa/test_be_core_video_handoff_api_gate.py`
- Create: `qa/REVIEW_BE_CORE_VIDEO_HANDOFF_API_20260803.md`

- [ ] **Step 1:** Read the route, schema, service and owner tests end-to-end; map authentication, ownership, status, identity, parent-chain and no-write assertions.
- [ ] **Step 2:** Add the smallest independent pytest coverage for unauthenticated access, A/B and cross-task/package hiding, unconfirmed/missing time/incomplete target, identity/parent corruption, repeated GET stability, exact response contract and full-table zero writes.
- [ ] **Step 3:** Run `backend/.venv/Scripts/python.exe -m pytest -q qa/test_be_core_video_handoff_api_gate.py` from the project root with the backend import path configured and a QA basetemp.
- [ ] **Step 4:** Run owner-focused `backend/tests/test_content_daily_tasks.py -k video_handoff`, relevant content contract regression, Ruff check and frozen-file format check.
- [ ] **Step 5:** Record environment, hashes, commands, expected/actual results, exit codes, zero Script/VideoTask/model/metering facts and one Gate A decision.

### Task 3: Gate B independent frontend verification

**Files:**
- Create: `qa/test_fe_package_version_tree_gate.mjs`
- Create: `qa/fe_package_version_tree_measurements.json`
- Create: `qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md`

- [ ] **Step 1:** Read the parser, view and owner test end-to-end; map N-account switching, pagination completeness, parent-chain fail-closed, late-response identity and weak/retry state transitions.
- [ ] **Step 2:** Add the smallest independent Node test for N accounts, cycles/orphans/cross-task or cross-identity parents, incomplete pagination, delayed response, 403 clearing, partial/blocked/weak/retry behavior and task-level citation boundaries.
- [ ] **Step 3:** Run owner package-version-tree plus package-read/confirm/revision/idempotency regressions, strict app/node typechecks, dependency lock checks and QA-isolated Vite build.
- [ ] **Step 4:** Independently verify 375/390/428 document/main/section scroll equals client width, no fixed footer obstruction, and critical account/version/retry controls are at least 44px; store structured measurements and screenshot hashes when browser evidence is available.
- [ ] **Step 5:** Record environment, hashes, commands, expected/actual results, exit codes and one Gate B decision.

### Task 4: Gate C independent BE-GEN pure-result verification

**Files:**
- Create: `qa/test_be_gen_revision_result_gate.py`
- Create: `qa/REVIEW_BE_GEN_REVISION_RESULT_20260803.md`

- [ ] **Step 1:** Read the frozen pure service and owner tests end-to-end; map all four revision types, structured-result validation, real citation/generation binding, compliance and parent/intention facts.
- [ ] **Step 2:** Add the smallest independent tests for all four types, refresh high-risk-claim blocking, A/B and intent/parent mismatch, generation/citation mismatch, client-owned identity/publish/overwrite fields, deterministic output and zero side-effect imports.
- [ ] **Step 3:** Assert `expected_parent_version` is only a later transaction CAS fact and is never interpreted as a child-package version.
- [ ] **Step 4:** Run the owner file, independent QA file, related BE-GEN regressions, Ruff and frozen-file format check; record one Gate C decision.

### Task 5: Traceability and completion verification

**Files:**
- Modify: `qa/TRACEABILITY_MATRIX.md`
- Modify: `qa/README.md`

- [ ] **Step 1:** Update `QA-NEXT-VIDEO-API-001`, `QA-NEXT-FE-VERSION-TREE-001` and `QA-NEXT-REV-RESULT-001` only from fresh independent evidence; leave unrelated future gates unchanged.
- [ ] **Step 2:** Run matrix uniqueness validation and execute all three new QA entries again after all edits.
- [ ] **Step 3:** Recompute report/test/matrix SHA256 values and verify frozen business SHA values have not drifted.
- [ ] **Step 4:** Report all three decisions separately, disclose unexecuted or blocked evidence, and state whether the default test-database runtime is clear for release.
