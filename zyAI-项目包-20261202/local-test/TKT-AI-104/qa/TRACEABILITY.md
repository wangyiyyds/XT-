# TKT-AI-104-QA Requirement–Evidence Traceability

Final state: all four approved producer manifests are present and pass the independent input/hash gate. Each PASS below is bounded to the synthetic, local-only RC1 candidate; prohibited production and paid-provider paths were not enabled.

| ID | Requirement | Current status | Required evidence | Failure condition |
|---|---|---|---|---|
| QA104-IN-001 | Four producer inputs and every declared file match frozen SHA256 | PASS | `current-gate.json`: `INPUTS_READY`, 19 files checked, missing/violations both empty | Missing input blocks; malformed manifest, path escape, duplicate path, or SHA mismatch revises. |
| QA104-RUN-001 | Local candidate starts without production credentials or default DB access | PASS | `evidence/runtime-smoke.json`: two migrations and two local start cycles; QA-only SQLite | Any production/PostgreSQL/default `test.db` access, secret requirement, or external connection blocks. |
| QA104-STOP-001 | Stop and repeat-start are deterministic; all candidate ports close | PASS | `evidence/runtime-smoke.json`: ports 8000/4173 closed after both cycles | Orphan listener, stale PID, or restart contamination revises. |
| QA104-AB-001 | Synthetic A/B agents cannot read or mutate each other's task/package/revision/script chain | PASS | `test_backend_candidate.py`; validated `fixtures.json`; A/B and corrupt reverse-link cases | Cross-agent disclosure/mutation, client-trusted ownership, or unlabelled synthetic identity revises. |
| QA104-IDEM-001 | Create/queue/retry/confirm/revision/script handoff replay safely | PASS | Backend independent reverse cases plus frontend idempotency/confirm/revision/script-handoff suites | Duplicate resource/charge-like side effect, key rotation after unknown result, or stale response acceptance revises. |
| QA104-ERR-001 | Empty, partial, 401/403/404/409/422/5xx/offline states fail closed and recover explicitly | PASS | Frontend package-read/confirm/preflight/revision/script-handoff suites; backend unauthenticated and conflict cases | Protected data survives 401/403, deterministic conflict can be resubmitted from stale state, or weak-network result is guessed. |
| QA104-COMP-001 | Unsubstantiated high-risk claims remain compliance-blocked | PASS | Fixture reverse validation plus backend compliance-blocking/zero-change case | Blocked claim becomes ready/confirmed/script/video/publish eligible or is presented as real evidence. |
| QA104-RESP-001 | 375/390/428 have no horizontal overflow or fixed obstruction; key controls are at least 44px | PASS | `evidence/static-evidence.json`; frozen UI measurements and three screenshots hash-verified | Any overflow, clipped body, fixed obstruction, hidden recovery, or sub-44px key control revises. |
| QA104-SAFE-001 | Real auth, production, model, billing, VideoTask, deployment, upload, and publishing remain unreachable | PASS | QA-only DB paths; local provider sentinels; no forbidden path recorded; port closure | Any forbidden endpoint, credential, provider, queue, billing, VideoTask, deploy, upload, or publish path is reached. |
| QA104-PKG-001 | Final package has reproducible instructions, evidence manifest, known limits, and one decision | PASS | `final-report.md`, `final-manifest.json`, producer manifests and QA evidence hashes | Missing command/result/version/owner attribution, unverifiable artifact, or more than one final decision revises. |

## Input dependency order

1. Validate BE, FIXTURE, FE, and UI manifests and their declared files.
2. If any manifest is missing, stop at `BLOCKED_BY_GATE` and list only the missing inputs.
3. If delivered input is malformed or its SHA/path boundary fails, stop at `REVISE` and name the single producer boundary.
4. Only after `QA104-IN-001` passes may runtime startup, A/B, recovery, compliance, responsive, and port-close evidence be executed.

## Producer manifest contract

Each producer must deliver the exact manifest path named in `input-contract.json`. The manifest is UTF-8 JSON with this shape:

```json
{
  "schema_version": 1,
  "ticket_id": "the producer ticket from input-contract.json",
  "status": "Review",
  "artifacts": [
    {
      "path": "relative/path/inside/the/producer/directory",
      "sha256": "64 hexadecimal characters"
    }
  ],
  "sources": [
    {
      "path": "frozen/path/relative/to/ai-content-marketing-platform",
      "sha256": "64 hexadecimal characters"
    }
  ]
}
```

- `artifacts` and `sources` must each contain at least one entry; an empty delivered manifest is `REVISE`, not ready.
- Artifact paths cannot be absolute, contain `..`, or escape that producer's directory.
- Source paths must stay within the producer's prefixes in `input-contract.json`; `backend/.local/test.db`, `.local`, environment files, runtime, and deploy paths are rejected before file reads.
- All SHA256 values are compared case-insensitively and reported in uppercase; a missing delivered file or mismatch is `REVISE`.

## Final dependency snapshot

`current-gate.json` records `INPUTS_READY`, `checked_files=19`, `missing=[]`, and `violations=[]`.
