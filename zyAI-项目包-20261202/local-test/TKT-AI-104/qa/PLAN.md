# TKT-AI-104 Local RC1 QA Implementation Plan

> **For agentic workers:** execute inline in the current QA task; do not create subagents or worktrees because the project is not a Git repository and the file lock is single-writer.

**Goal:** Build a deterministic, standard-library-only QA gate for the isolated RC1 local-test candidate and execute it only after the BE, FIXTURE, FE, and UI inputs arrive.

**Architecture:** A single Python entry reads a fixed JSON input contract, validates each producer manifest and every declared SHA256 under `local-test/TKT-AI-104`, then reports `BLOCKED_BY_GATE`, `REVISE`, or `APPROVE`. A separate traceability matrix maps every user-test requirement to its evidence and failure condition; final runtime evidence is written only under this QA directory.

**Tech Stack:** CPython standard library (`argparse`, `hashlib`, `json`, `pathlib`, `unittest`). No new dependency, service, database, model, network, build, deployment, or Git operation.

## Global Constraints

- Only `ai-content-marketing-platform/local-test/TKT-AI-104/qa/**` is writable.
- Existing `qa/backend/frontend/design`, dependencies, lockfiles, `.runtime`, `.local`, `deploy`, and `backend/.local/test.db` are read-only; the default test database must not be read, copied, restored, or deleted.
- Production/PostgreSQL, real accounts, paid models, billing, VideoTask creation, external queues, deployment, upload, and publishing remain unreachable.
- Missing producer inputs are `BLOCKED_BY_GATE`; malformed or hash-mismatched delivered inputs are `REVISE`; only complete, validated inputs may proceed to runtime gates.

---

### Task 1: Freeze the QA interfaces

**Files:**
- Create: `local-test/TKT-AI-104/qa/TRACEABILITY.md`
- Create: `local-test/TKT-AI-104/qa/input-contract.json`

**Interfaces:**
- Consumes: producer manifests at `backend/manifest.json`, `fixtures/manifest.json`, `frontend/manifest.json`, and `ui/manifest.json`.
- Produces: exact manifest schema and requirement IDs used by the gate and final report.

- [x] Record the ten requirement IDs, failure conditions, evidence locations, and initial `BLOCKED_BY_GATE` state.
- [x] Freeze the four producer manifest locations and strict SHA entry schema in `input-contract.json`.

### Task 2: TDD the input SHA gate

**Files:**
- Create: `local-test/TKT-AI-104/qa/test_gate.py`
- Create: `local-test/TKT-AI-104/qa/gate.py`

**Interfaces:**
- Consumes: `input-contract.json` plus a caller-supplied candidate root.
- Produces: process exit `0` for a complete matching candidate, `2` for missing inputs, and `1` for delivered-but-invalid inputs; JSON output includes status, missing inputs, violations, and checked file count.

- [x] Write tests that prove missing/empty manifests block or revise, matching SHA entries pass, mismatches revise, and paths cannot escape the producer/project boundaries.
- [x] Run the tests before `gate.py` exists and confirm the expected RED failure (`5 failures`, all caused by the missing gate).
- [x] Implement the minimum standard-library gate.
- [x] Run the focused tests and confirm GREEN (`6 tests`, exit 0).

### Task 3: Record the current gate state

**Files:**
- Create: `local-test/TKT-AI-104/qa/current-gate.json`

**Interfaces:**
- Consumes: the real `local-test/TKT-AI-104` candidate root.
- Produces: a machine-readable dependency snapshot without starting a service or reading a database.

- [x] Run the gate once against the real candidate root.
- [x] Record exact missing producer inputs and their unblock paths in `current-gate.json`; do not repeatedly poll unchanged state.

### Task 4: Execute the final candidate gate after all inputs arrive

**Files:**
- Create or update only: `local-test/TKT-AI-104/qa/final-report.md`, `local-test/TKT-AI-104/qa/final-manifest.json`, and runtime evidence below this QA directory.

**Interfaces:**
- Consumes: four SHA-validated producer inputs and their approved local-only run instructions.
- Produces: one final `APPROVE`, `REVISE`, or `BLOCK` decision.

- [x] Verify frozen source and lockfile SHA values before any startup.
- [x] Execute the documented local startup and stop paths without production credentials or the default database.
- [x] Cover synthetic A/B isolation, idempotency/retry, error recovery, compliance blocking, 375/390/428, and accessibility/44px requirements.
- [x] Confirm all candidate ports are closed and no external/model/billing/publish path was reached.
- [x] Hash the final report, manifest, and evidence and submit `MESSAGE_TO_LEADER`.
