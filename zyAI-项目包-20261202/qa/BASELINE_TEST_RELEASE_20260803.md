# TKT-AI-101-QA 测试版全量基线（2026-08-03）

## 结论

在项目经理授予 `LOCK-AI-101-TEST-DB`、其他实现者停止共享测试库测试且确认无外部 pytest 进程后，当前后端快照全量为 **217 passed**；Ruff 规则、前端严格类型检查、隔离构建及当前有效 QA 入口通过。该基线仍**不是全绿发布结论**：后端全目录格式检查有 26 个既有文件需格式化；两个历史 QA 入口锁定旧前端契约而漂移。五个下一门在收到项目经理明确 Review 冻结 SHA 前统一为 `BLOCKED_BY_GATE`，不得据开发现场或本基线提前放行。

## 最终只读快照

- Python `3.12.10`；pytest `8.3.5`；Ruff `0.9.10`。
- Node.js `v24.14.0`；Vite `5.4.21`。
- 后端 `app+tests`：82 个 Python 文件，聚合 SHA256 `DD1314542CD2FE780325C668A987AF0BE0BC3BD4A8528BFD6EC008F99264FD40`。
- 前端 `src+scripts`：46 个 TS/Vue/MJS 文件，聚合 SHA256 `A8E85EC13EE219E8FF17929F6ECAC7FE188EA3614440B10147A66876256E3605`。
- `backend/uv.lock`：`7FE3F3B8D5192B213E79050E796C7FF59D05DD1300AE1CDFAF45B9A28129DDAA`。
- `frontend/pnpm-lock.yaml`：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`。
- QA 隔离构建 `qa/build-test-baseline-20260803-r2`：60 文件，聚合 SHA256 `7D7BB2592F94B5168F4E9E0EAEACCA443AA7550A88EF93A0CC4C89E5E61314F3`。
- 当前开发现场关键只读 SHA：
  - `backend/app/services/matrix_revisions.py`：`129CFD19C631197130D1F5301E1A461637390C0A379AF336FA1F2A09E27E3369`
  - `backend/tests/test_matrix_revisions.py`：`826B4FE7637C197AE9C84CDDEA51611CD5B5CFFBDBDFACE22C8E0C487898DCFD`
  - `backend/tests/test_content_daily_tasks.py`：`7EF082BA4FD7EED21162DF1411E552F60B7953D86E8FA0FAF74D579761F44507`
  - `frontend/src/utils/packageRead.ts`：`A8F08CDFF1578F3FBD10BED69D6285C868C62524450BC4582CCBBFC208C9AF8F`
  - `frontend/src/views/content/MatrixDailyTaskView.vue`：`34FBD7FE1051784674B85D4DC2CF07294FE31BD77A311362E9C8FEB9A231A8D2`
  - `frontend/scripts/test-package-version-tree.mjs`：`91B8A31D461691E2A4A55DAF706EC7C0520F4D95F2CC9E0D409A849042667FE4`

聚合 SHA 算法：按相对路径排序，将 `relative_path|file_sha256` 以 LF 连接后计算 UTF-8 SHA256。

## 后端

| 命令/环境 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| `.venv/Scripts/python.exe -m pytest -q --basetemp ../qa/.pytest-baseline-20260803-r5`，禁用 cacheprovider，独占 `backend/.local/test.db` | 当前快照全量稳定执行 | `217 passed`，633 warnings，49.53s | 0 |
| `.venv/Scripts/python.exe -m ruff check app tests --no-cache` | 0 规则错误 | `All checks passed!` | 0 |
| `.venv/Scripts/python.exe -m ruff format --check app tests --no-cache` | 全目录已格式化 | 26 files would be reformatted，56 files already formatted | 1 |

格式检查命中文件：`auth.py`、`dashboard.py`、`interactions.py`、`publishing.py`、`topics.py`、`webhooks.py`、`celery_app.py`、`check_config.py`、`config.py`、`account_tokens.py`、`ai_video.py`、`capabilities.py`、`encryption.py`、`errors.py`、`knowledge.py`、`llm.py`、`platforms/__init__.py`、`platforms/douyin.py`、`platforms/factory.py`、`platforms/http.py`、`stock.py`、`storage.py`、`tts.py`、`video.py`、`video_quotes.py`、`tests/test_integrations.py`。QA 未修改这些业务文件。

633 条警告均为 `python-jose` 内部 `datetime.utcnow()` 弃用提示；未出现产品断言失败，保留为依赖维护风险。

### 共享测试库并发污染记录

- 本任务早期在旧快照得到 192 passed；随后 BE-CORE/BE-GEN/FE 文件继续交付，该结果不再代表最终快照。
- 当前快照第一次复跑与外部 pytest 进程重叠，出现 19 failed/198 passed；第二次仍重叠，出现 11 failed/206 passed。失败集中表现为短信验证码 429、跨测试全表行数变化和 SQLite 并发写入，均与共享 `backend/.local/test.db` 被多进程同时使用一致。
- 项目经理随后授予 `LOCK-AI-101-TEST-DB`，其他实现者停止共享库测试；QA 确认 10:23 启动的两个外部 Python 测试进程已自然结束，未停止任何进程。独占复跑 217 passed，因此前述两组污染结果作废，不作为产品失败或通过证据。
- 风险规则：默认 pytest 测试库不可并行复用；今后全量/专项若共用 `backend/.local/test.db`，必须先取得测试库锁或使用经 Ticket 批准的独立数据库入口。

## 前端

| 命令 | 实际 | 退出码 |
|---|---|---|
| `vue-tsc --project tsconfig.app.json --noEmit --incremental false` | 严格应用类型检查 0 错误、未写 tsbuildinfo | 0 |
| `tsc --project tsconfig.node.json --noEmit --incremental false` | Vite 配置类型检查 0 错误 | 0 |
| `vite build --outDir ../qa/build-test-baseline-20260803-r2 --emptyOutDir` | `998 modules transformed`，输出仅在 QA | 0 |
| `test-idempotency-intent.mjs` | 32 passed | 0 |
| `test-package-confirm.mjs` | 30 passed | 0 |
| `test-package-read.mjs` | 19 passed | 0 |
| `test-package-version-tree.mjs` | 15 passed；仅记录开发现场回归，不放行版本树门 | 0 |
| `test-revision-preflight.mjs` | 26 passed | 0 |

## 现有 QA 入口

- `run_baseline.ps1 -MatrixOnly`：加入五个下一门后为 45 个唯一编号，exit 0。完整模式仍指向不存在的根级 `.venv` 并依赖 PATH 中的 pnpm，本次未把该旧包装器冒充为成功入口。
- Python pytest 式入口：`test_be_core_package_confirm_gate` 2、`test_be_gen_trusted_rotation` 9、`test_begen_r3_gate` 8、`test_begen_rotation_gate` 3、`test_fe_package_read_gate` 2、`test_matrix_generation_review` 2、`test_ui_gate4_static` 4，合计 30 passed。
- Python 脚本式入口：`test_fe_idempotency_r3_static.py` 7 checks、`test_video_handoff_gate_stdlib.py` 12 checks，直接执行均 exit 0；以 pytest 收集因没有测试函数返回 exit 5，故不将收集器退出码误报为功能失败。
- Node QA 入口：人工确认 31、包身份错配 2、预检状态 6、R2 存储 fail-safe、R3 原子写共 5 个文件全部 exit 0。
- 历史入口漂移 1：`test_fe_runtime_evidence.py` 固定期望 View SHA `D7C0...`，当前 View 为 `34FBD7...`，收集 exit 2。它验证旧 R4 截图批次，不能替代当前三宽证据。
- 历史入口漂移 2：`test_fe_task_gate_static.py` 仍要求早期 `ActualCitation[]` 和“生成结果暂不可用”占位；当前已通过 PACKAGE-READ/确认接线，结果 4 passed、2 failed，exit 1。该失败属于 QA 历史断言过期，不据此判定现行业务缺陷。

## 横向安全核对

- A/B：后端全量及既有包读取、确认、轮换、合规 QA 已执行；五个下一门仍须逐门冻结并做越权反例。
- 幂等：前端 32 项、确认单 pending/迟到、后端全量事务与重复用例在独占快照通过。
- 合规：BE-GEN R3/轮换/生成审查入口通过；可信改稿结果与共享持久化仍为 `BLOCKED_BY_GATE`。
- 弱网与三宽：现有确认/预检/原子写及已验收 375/390/428 证据可追溯；新版本树与最终 E2E 不得沿用旧三宽证据放行。
- 全程未连接生产、未调用真实或付费模型、未计费、未部署、未上传、未发布。

## 下一门

五个唯一编号、失败条件、命令与证据入口见 `qa/NEXT_TEST_VERSION_GATES_20260803.md` 及追踪矩阵。开发现场已有部分对应文件与自测，但未收到项目经理明确 Review 冻结 SHA，当前状态全部为 `BLOCKED_BY_GATE`。
