# TKT-AI-104 Backend Local Candidate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a credential-free, reproducible local backend candidate from the frozen backend without touching its default database or any external service.

**Architecture:** Copy only the frozen application, Alembic migrations, and dependency lock inputs into this new candidate directory. PowerShell lifecycle scripts run the copied source on loopback with an absolute candidate-owned SQLite database, all external providers disabled, and process identity recorded for fail-closed shutdown. Immutable manifests prove source-copy equality and candidate integrity; a smoke script starts, checks health/OpenAPI/auth rejection, and always stops the service.

**Tech Stack:** PowerShell 7/Windows PowerShell, CPython 3.12 frozen virtual environment, FastAPI/Uvicorn, Alembic, SQLite, SHA-256.

## Global Constraints

- Write only below `ai-content-marketing-platform/local-test/TKT-AI-104/backend/**`.
- Never read, write, copy, restore, or use `backend/.local/test.db`.
- Existing backend, frontend, QA, design, runtime, deployment, lock, and dependency files remain read-only.
- Bind only to `127.0.0.1`; use only candidate-owned `.local/tkt-ai-104.db` and logs.
- Disable LLM, TTS, stock, external storage, SMS, publishing credentials, PostgreSQL, Redis/Celery execution, VideoTask creation, billing, deployment, and publication.
- Do not leave a listener after verification.
- This workspace is not a trusted Git repository; no commit, branch, worktree, push, or deployment step is permitted.

---

### Task 1: Freeze the candidate source copy

**Files:**
- Copy: frozen `backend/app/**` to `app/**`
- Copy: frozen `backend/alembic/**` to `alembic/**`
- Copy: `alembic.ini`, `pyproject.toml`, `requirements.txt`, and `uv.lock`
- Create: `manifests/source-copy.json`

**Interfaces:**
- Consumes: the approved frozen backend tree, excluding `.local`, `.venv`, tests, caches, logs, and generated files.
- Produces: a runnable candidate tree whose copied files have the same SHA-256 as their source counterparts.

- [ ] Copy only the explicit source paths; do not recursively copy the backend root.
- [ ] Generate a JSON row for every copied file with source path, candidate path, source SHA-256, candidate SHA-256, and equality result.
- [ ] Fail if any copied hash differs.

### Task 2: Add fail-closed lifecycle scripts

**Files:**
- Create: `env.local.example`
- Create: `Start-Backend.ps1`
- Create: `Stop-Backend.ps1`
- Create: `Verify-Candidate.ps1`

**Interfaces:**
- Consumes: copied source, frozen `.venv` Python path or explicit `-PythonExecutable`, immutable manifests.
- Produces: an isolated loopback process and a candidate-owned process-state file.

- [ ] Set all safety-critical providers and credential variables explicitly to disabled/empty local-test values.
- [ ] Run Alembic against the absolute candidate SQLite URL before launching Uvicorn.
- [ ] Refuse an occupied port, a live prior candidate state, manifest drift, non-loopback host, or missing Python executable.
- [ ] Record PID, Python executable, port, start time, and candidate root.
- [ ] Stop only when the recorded root and executable match; otherwise fail without terminating a process.

### Task 3: Add an always-clean smoke gate

**Files:**
- Create: `Smoke-Test.ps1`
- Create at runtime: `evidence/smoke-result.json`

**Interfaces:**
- Consumes: lifecycle scripts and port `18081` by default.
- Produces: machine-readable evidence for health, OpenAPI route presence, unauthenticated rejection, database location, and listener cleanup.

- [ ] Start the candidate and require `GET /api/v1/health` to return `200` with `status=ok`.
- [ ] Require `GET /openapi.json` to return `200` and contain the frozen script-draft handoff route.
- [ ] Require unauthenticated `GET /api/v1/topics` to return `401`.
- [ ] Stop in `finally`, then prove the candidate port no longer accepts connections.
- [ ] Write evidence without tokens, cookies, passwords, or response headers.

### Task 4: Produce immutable delivery evidence

**Files:**
- Create: `README.md`
- Create: `RISK_REPORT.md`
- Create: `manifests/candidate-files.sha256`
- Create: `artifacts/TKT-AI-104-backend-candidate.zip`
- Create: `artifacts/TKT-AI-104-backend-candidate.zip.sha256`

**Interfaces:**
- Consumes: all immutable candidate files and successful smoke evidence.
- Produces: a reviewable local candidate archive and exact SHA-256 evidence.

- [ ] Document prerequisites, start, health check, stop, smoke, replay, isolated paths, and explicit prohibitions.
- [ ] Hash every immutable candidate file while excluding `.local`, runtime evidence, and `artifacts`.
- [ ] Verify the manifest, create the archive without mutable runtime state, hash it, and list exact untested risks.
- [ ] Perform a final start/stop replay and confirm no listener remains.
