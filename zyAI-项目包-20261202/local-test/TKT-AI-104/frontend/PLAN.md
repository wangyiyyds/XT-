# TKT-AI-104 Frontend Local Candidate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reproducible, localhost-only RC1 frontend candidate from the frozen `frontend` source with safe configuration, startup guidance, responsive evidence, and SHA-256 manifests.

**Architecture:** Vite reads the frozen frontend in place and writes only to this ticket directory. The compiled API base is fixed to `http://127.0.0.1:8000/api/v1`; a Python standard-library SPA server binds only to `127.0.0.1`. Evidence exercises the real compiled candidate without credentials or backend integration.

**Tech Stack:** Vue 3, TypeScript, Vite 5, Node.js, Python 3 standard library, PowerShell, SHA-256.

## Global Constraints

- Write only under `ai-content-marketing-platform/local-test/TKT-AI-104/frontend/**`.
- Existing `frontend`, `backend`, `qa`, `design`, `.runtime`, `deploy`, package files, lock files, and default `test.db` are read-only.
- Do not connect to production, real accounts, databases, models, billing, queues, or real platforms.
- Do not claim backend authentication, API flows, A/B isolation, or synthetic fixture integration as passed in this frontend-only gate.
- Add no dependency and create no Git branch, worktree, commit, deployment, upload, or publication.

---

### Task 1: Freeze source inputs and candidate tooling

**Files:**
- Create: `tools/hash-manifest.mjs`
- Create: `.env.local.example`
- Create: `serve_frontend.py`
- Create: `README.md`
- Create: `manifests/source-before.sha256`

**Interfaces:**
- Consumes: frozen `frontend/src/**`, Vite configuration, package metadata, and lock files.
- Produces: a deterministic source manifest and a localhost-only static SPA server.

- [x] **Step 1:** Implement the Node standard-library manifest tool to hash the frozen build inputs and candidate outputs in sorted relative-path order.
- [x] **Step 2:** Run the tool before building and save `manifests/source-before.sha256`.
- [x] **Step 3:** Add a credential-free configuration template containing only localhost values.
- [x] **Step 4:** Add a Python SPA fallback server fixed to `127.0.0.1`, default port `4173`, and candidate `dist`.
- [x] **Step 5:** Document exact build/start/stop commands, verified states, excluded integration claims, and safety boundaries.

### Task 2: Build isolated RC1 candidate

**Files:**
- Create: `dist/**`
- Create: `BUILD_INFO.json`
- Create: `manifests/source-after.sha256`

**Interfaces:**
- Consumes: frozen source and existing installed dependencies without modification.
- Produces: static Vite assets with local API base and no source maps.

- [x] **Step 1:** Build with `VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1`, `VITE_BASE_PATH=/`, and `--outDir` pointing to this ticket's `dist`.
- [x] **Step 2:** Hash source inputs again and require byte-identical before/after manifests.
- [x] **Step 3:** Scan candidate text assets for production URLs and common credential assignments; any match blocks delivery.
- [x] **Step 4:** Record build timestamp, tool versions, source manifest SHA, API base, module count, and explicit unverified integration boundaries in `BUILD_INFO.json`.

### Task 3: Verify local boot and responsive baseline

**Files:**
- Create: `evidence/frontend-responsive-measurements.json`
- Create: `evidence/frontend-375.png`
- Create: `evidence/frontend-390.png`
- Create: `evidence/frontend-428.png`

**Interfaces:**
- Consumes: compiled `dist` through `serve_frontend.py`.
- Produces: raw measurements and screenshots from the real candidate.

- [x] **Step 1:** Start the candidate on `127.0.0.1:4173` and confirm the listener command line points to this ticket directory.
- [x] **Step 2:** Open the real `/auth/login` candidate at 375, 390, and 428 pixels without credentials; measure document overflow, element bounds, fixed obstruction, primary action size, and visible initial state.
- [x] **Step 3:** Verify the SPA fallback on an unknown route and record it as a frontend routing smoke check only.
- [x] **Step 4:** Capture three screenshots and raw JSON, then stop the server and require ports `4173`, `5173`, and `8000` to have no listeners created by this gate.

### Task 4: Final manifests and review handoff

**Files:**
- Create: `manifests/artifacts.sha256`
- Update: `README.md`

**Interfaces:**
- Consumes: all candidate files and evidence.
- Produces: reviewer-verifiable SHA-256 inventory and limitations report.

- [x] **Step 1:** Generate a sorted SHA-256 manifest for candidate deliverables, excluding self-referential manifest output.
- [x] **Step 2:** Re-run source drift comparison, sensitive scan, candidate server smoke, and listener cleanup checks.
- [x] **Step 3:** Report exact files, hashes, measured states, untested integration, risks, and Review status; stop without continuing to QA/UI work.

### R1: Login password toggle accessibility revision

- [x] Add a dedicated failing check before production code.
- [x] Replace the Vant icon-only action with one native `button` while preserving the password field and login flow.
- [x] Verify a 44×44px target, native focus semantics, dynamic accessible name, and password/text restoration at 375/390/428.
- [x] Run isolated typecheck and production build, then refresh candidate evidence and manifests.
