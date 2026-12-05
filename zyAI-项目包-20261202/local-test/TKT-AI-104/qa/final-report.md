# TKT-AI-104-QA Final Local User-Test Candidate Review

## Decision

**APPROVE** — the frozen RC1 local-only candidate has a complete, reproducible evidence chain for synthetic user testing. This decision does not authorize or claim production, PostgreSQL, real-account, model, billing, VideoTask execution, deployment, upload, or publishing validation.

## Identity, boundary, and environment

- Ticket/lock: `TKT-AI-104-QA` / `LOCK-AI-104-QA`; owner `智营程序员5`.
- Writable boundary: only `ai-content-marketing-platform/local-test/TKT-AI-104/qa/**`.
- Runtime: Windows, CPython 3.12.10, Node.js v24.14.0, Vite 5.4.21, vue-tsc 2.2.12.
- Databases used: `qa/runtime/backend/final-candidate.db` and `qa/runtime/server-smoke/tkt-ai-104-final.db` only. The prohibited `backend/.local/test.db` was not read, written, copied, restored, or used as a baseline.
- Providers: SMS/LLM/TTS/stock disabled for runtime smoke; Redis pointed to an unreachable loopback sentinel. No external network or provider was required.

## Frozen inputs

| Producer | Manifest SHA256 | Gate result |
|---|---|---|
| backend | `56EC62E1E13FD227B8852AAF1209743678DD49C234A28853ABF08A745AAB4FB5` | matched |
| fixtures | `FA15881B0F89866B0CBCBC6ABAE53989C08F9DEB75EA7101F68E2DF9BE6C2024` | matched |
| frontend R1 | `BE3C9D52C223F8516CB000A271867381031FDE98332F59539A32DA51320FFA1F` | matched |
| UI R1 | `E39CE0276C5EA195872B8B952145DEE188126302113BD38F804A861629EA39D5` | matched |

The independent gate returned `INPUTS_READY`, checked 19 declared files, and reported no missing inputs or violations. The frontend source-before/source-after lists were identical; 52 frozen source files and 60 frozen production-build files matched. A fresh isolated QA build reproduced all 60 frozen dist hashes.

## Independently executed evidence

| Gate | Command/entry | Actual result |
|---|---|---|
| Input/hash gate | `python -B gate.py --output current-gate.json` | exit 0; `INPUTS_READY`; 19 checked; 0 missing; 0 violations |
| Backend isolated reverse gate | `python -B -m pytest -q -p no:cacheprovider test_backend_candidate.py` | exit 0; 4 QA nodes passed, encapsulating 7 focused ownership/idempotency/compliance/corrupt-chain cases; 135 deprecation/config warnings |
| Synthetic fixture | `python -B validate_fixture.py`; `python -B -m unittest -v test_validate_fixture.py` | valid fixture; 6 tests passed |
| Start/stop | `python -B runtime_smoke.py` | two migrations and two backend/frontend start cycles passed; health/OpenAPI 200, unauthenticated topics 401, login/product 200; ports 8000/4173 closed |
| Frontend contract/recovery | one Node test run over eight frozen scripts | 8 suites passed; internal checks: 32 idempotency, 1 login, 30 confirm, 19 read, 42 revision execution, 15 version tree, 26 preflight, 88 script handoff (253 total checks), 0 failed |
| Strict typecheck | vue-tsc app and node projects with QA-only build-info paths | both exit 0 |
| Production build | Vite with output under `qa/runtime/frontend-build` | exit 0; 998 modules transformed |
| Static/UI evidence chain | `python -B verify_static_evidence.py` | exit 0; 52 source and 60 dist files checked; 375/390/428, 44×44, native button, tab order, dynamic accessible name and toggle/restore all passed |

## Requirement result

The ten IDs in `TRACEABILITY.md` are all `PASS`:

1. Input manifests and all declared hashes match.
2. The candidate starts on loopback with QA-only SQLite and no production credential.
3. Repeat migration/start/stop is deterministic and tested ports close.
4. Synthetic A/B ownership and corrupted reverse links fail closed.
5. Create/confirm/revision/script-handoff retry and idempotency contracts pass, including unknown-result recovery and stale-response rejection in the frozen frontend suites.
6. Authentication, not-found, conflict, validation, server, offline/weak-network, partial and recovery states are covered by the focused frontend/backend gates without inferred success.
7. Compliance-blocked claims cannot advance and the tested rejection leaves no business change.
8. Frozen UI evidence for 375/390/428 has no horizontal overflow/outside element/fixed obstruction; the password control is a native 44×44 button with tab order and a dynamic accessible name.
9. Real auth, production/PostgreSQL, external models, billing, VideoTask execution, deploy/upload/publish paths remained unreachable.
10. This report, the traceability matrix, machine-readable evidence, runtime logs and final manifest provide a reproducible handoff.

## Evidence ownership and limits

- Backend A/B, idempotency, compliance, corrupt-chain and runtime checks were executed independently by QA against the frozen local candidate and new QA-only SQLite files.
- Responsive and accessibility measurements/screenshots were produced by the approved FE/UI gates; QA independently verified their manifests, file hashes, measurement assertions and binding to the frozen frontend manifest. QA did not claim a new browser capture.
- Business contract recovery is verified by isolated ASGI/backend tests and frozen frontend logic suites. The two-cycle process smoke verifies startup, HTTP availability and shutdown, not a real authenticated browser E2E.
- The two QA SQLite files and build evidence are intentionally retained under the QA lock for audit. Backend test warnings are deprecation/configuration warnings and did not change the exit result; they are a maintenance risk, not an RC1 blocker.
- Production/PostgreSQL, real accounts, external models, billing, real VideoTask processing, platform authorization, deployment, upload and publication remain untested and prohibited, not product failures.

## Next action

Project manager may review the final manifest and release `LOCK-AI-104-QA`. Any move beyond local synthetic user testing requires a separately authorized Ticket.
