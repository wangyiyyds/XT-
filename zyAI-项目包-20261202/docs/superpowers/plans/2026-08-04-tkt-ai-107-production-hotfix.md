# TKT-AI-107 Production Frontend Hotfix Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish the approved one-click video-plan frontend fix to `https://ai.huixuanjia.com/` without changing the backend, database contents, configuration, network, or any other server program.

**Architecture:** Transfer one frozen Vue source file into the existing `/opt/zhiying-ai/app` build context, rebuild only the shared runtime image needed by the `backend` service, and recreate only that service with `--no-deps`. Before mutation, freeze source, PostgreSQL, restricted configuration, current image, containers, listeners, health, and other-program baselines; roll back immediately on any failed gate.

**Tech Stack:** Alibaba Cloud Workbench, Docker Compose, PostgreSQL 15 backup tools, Vue 3/Vite Docker multi-stage build, SHA-256.

## Global Constraints

- The only server source write is `/opt/zhiying-ai/app/frontend/src/views/content/TopicChatView.vue`.
- The only service mutation is Compose project `zhiying_ai`, service `backend`; never run `down`, never use `--volumes`, and never recreate postgres, redis, worker, or beat.
- Do not read or output `.env`; only copy it in place with mode `0600` and compare size/hash.
- Do not call LLM, video, TTS, SMS, media, billing, publishing, or other real platform APIs.
- Any identity, backup, build, health, listener, or isolation failure stops the release and preserves/restores the original backend.

---

### Task 1: Restore and verify the server channel

**Files:**
- Update: `deployments/TKT-AI-107/PREFLIGHT.md`
- Update: `Tickets.md`

- [ ] Confirm Workbench is attached to `39.97.255.232` and `hostname` is exactly `iZ2ze7j78cztapjxez341xZ`.
- [ ] Confirm `/opt/zhiying-ai/app` exists and exactly five running containers belong to Compose project `zhiying_ai`.
- [ ] Record current backend image ID, container/restart states, normalized listening sockets, disk free space, loopback/public health, and non-target program baseline without reading environment values.
- [ ] Activate `LOCK-AI-107-RELEASE` only when every read-only fact matches; otherwise keep `Blocked`.

### Task 2: Freeze rollback inputs

**Files:**
- Update: `deployments/TKT-AI-107/ROLLBACK.md`
- Create: `deployments/TKT-AI-107/BACKUP_RECORD.md`

- [ ] Create one mode-`0700` `/opt/zhiying-ai/backups/TKT-AI-107-YYYYMMDD-HHMMSS` directory after validating its absolute prefix.
- [ ] Copy the production Vue source and `.env` in place, archive the application source, tag the exact current backend image, and record size/mode/SHA without displaying `.env`.
- [ ] Create a PostgreSQL custom-format dump, require non-empty output and a successful `pg_restore --list`, and record its SHA.
- [ ] Verify all rollback paths, source hashes, image IDs/tags, dump list, and current health before any source write.

### Task 3: Apply and build the one-file hotfix

**Files:**
- Write on server: `/opt/zhiying-ai/app/frontend/src/views/content/TopicChatView.vue`
- Create: `deployments/TKT-AI-107/DEPLOY_RECORD.md`

- [ ] Transfer only the frozen Vue file and verify server SHA256 equals `66958D96E3836361632F6C8A791001B77C65E9329E833ABF15AD889DE04223FE`.
- [ ] Run the frontend one-click regression test inside an isolated build context if available, then build only the `backend` image from the existing two Compose files while the original backend keeps serving.
- [ ] Reconfirm original health, image backup tag, source/config/database backups, port ownership, and non-target baselines.
- [ ] Recreate only backend with `docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml up -d --no-deps --force-recreate backend`.

### Task 4: Verify or roll back

**Files:**
- Create: `deployments/TKT-AI-107/POSTCHECK.md`
- Update: `Tickets.md`

- [ ] Wait within a fixed bound for backend healthy; compare all five target containers, restart counts, listeners, and non-target programs to the preflight baseline.
- [ ] Require loopback/public home and health HTTP 200, unauthenticated protected endpoint 401/403, zero recent critical backend log patterns, and production assets containing “一键生成视频方案”.
- [ ] Do not click the one-click button during automated smoke because that would call a paid LLM; hand the visible button to the user for the final real-generation check.
- [ ] If any gate fails, execute `ROLLBACK.md`, verify restored health/baselines, and keep the Ticket `Blocked`; only complete the Ticket after all non-billable checks pass.
