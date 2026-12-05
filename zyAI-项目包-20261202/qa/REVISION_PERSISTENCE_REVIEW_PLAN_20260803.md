# TKT-AI-101-QA Shared Revision Persistence Review Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to execute this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Independently decide whether the frozen BE-CORE shared revision-persistence transaction is safe, isolated, idempotent and exact.

**Architecture:** Backend business files remain read-only. A preserved copy of backend source and tests is created under `qa/runtime-revision-persistence-20260803/backend`; its existing conftest therefore writes only to the copy's `.local/test.db`. The independent QA entry freezes source hashes and adds focused reverse assertions while owner and merged/full tests execute solely in the preserved copy.

**Tech Stack:** CPython 3.12, pytest, FastAPI, SQLAlchemy async SQLite, Ruff, SHA256 evidence.

## Global Constraints

- Only `ai-content-marketing-platform/qa` may be edited; backend/frontend/design are read-only.
- Never use or delete `backend/.local/test.db`; keep the QA runtime copy after completion and report its path, file count and byte size.
- Do not connect production or PostgreSQL, start servers, install dependencies, call real/paid models, meter, deploy, upload or publish.
- The workspace is not a Git repository; use directory locks, not branches or worktrees.
- Give exactly one `APPROVE` or one minimal `REVISE` for this gate.

---

### Task 1: Freeze and preserve an isolated runtime

**Files:**
- Read: `Tickets.md`
- Read: frozen backend implementation, test, schema, route, `matrix_revisions.py`, and `uv.lock`
- Create: `qa/runtime-revision-persistence-20260803/backend/**`

- [ ] Confirm no Python/pytest process started in the current review window.
- [ ] Verify all frozen SHA256 values, including unchanged schema, route, `matrix_revisions.py`, and `uv.lock`.
- [ ] Copy backend `app`, `tests`, `alembic`, `pyproject.toml`, `alembic.ini`, and `uv.lock` into the QA runtime without copying `.venv` or the default `.local` database.
- [ ] Verify the copied frozen files match the authoritative read-only source byte-for-byte.

### Task 2: Trace the transaction and owner coverage

**Files:**
- Read: copied `app/services/content_daily_tasks.py`
- Read: copied `tests/test_content_daily_tasks.py`

- [ ] Trace the API-facing service through ownership, confirmed parent, parent-chain, CAS, idempotency and single-transaction writes.
- [ ] Map owner tests for A/B and cross-task hiding, server child version, same-key replay, different fingerprint, concurrent CAS, constraint rollback, and exact citation/rotation/compliance/claim inheritance.
- [ ] Confirm no code recomputes rotation fingerprint or similarity and no model, metering or publishing path is invoked.

### Task 3: Add the independent reverse gate

**Files:**
- Create: `qa/test_be_core_revision_persistence_gate.py`

- [ ] Add exact frozen-hash and source-boundary assertions.
- [ ] Add independent assertions that the owner dynamic tests cover every required negative path and full-table zero residue.
- [ ] Add direct persistence-fact assertions proving `expected_parent_version` is CAS input, while the server assigns the child version.
- [ ] Run the independent gate against the copied backend import path and copied test database.

### Task 4: Execute isolated verification

**Files:**
- Write only: copied backend `.local/test.db`, QA basetemp directories and QA reports.

- [ ] Run owner `-k revision_result` eight-test gate in the copied backend.
- [ ] Run the independent QA gate plus relevant content-daily/contract/revision/generation/rotation/compliance regressions in the copied backend.
- [ ] Run the copied backend full pytest suite if runtime remains within the previous baseline envelope.
- [ ] Run Ruff check and format check on frozen changed files, then the relevant copied backend scope.

### Task 5: Report and traceability

**Files:**
- Create: `qa/REVIEW_BE_CORE_REVISION_PERSISTENCE_R2_20260803.md`
- Modify: `qa/TRACEABILITY_MATRIX.md`
- Modify: `qa/NEXT_TEST_VERSION_GATES_20260803.md`
- Modify: `qa/README.md`

- [ ] Record environment, commands, expected/actual results, exit codes, frozen SHA values, copied database path and retained runtime size.
- [ ] Update only `QA-NEXT-REV-PERSIST-001` from fresh evidence; leave final E2E blocked.
- [ ] Rerun the independent gate, matrix uniqueness validation and report/hash checks after all edits.
- [ ] Report one decision and whether any QA runtime process remains.
