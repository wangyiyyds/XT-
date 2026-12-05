# TKT-AI-101-QA / BE-CORE 共享改稿持久化独立复验

- 复验时间：2026-08-03 11:49—12:05（Asia/Shanghai）
- 唯一结论：`APPROVE`
- 写入边界：仅新增/更新 `qa` 测试、计划、报告与追踪记录；`backend`、`frontend`、`design` 全程只读。
- 运行环境：Windows；CPython 3.12.10；pytest 8.3.5；Ruff 0.9.10；测试配置 `ENVIRONMENT=test`、`LLM_PROVIDER=mock`。

## 验收问题与结论

冻结实现满足本门唯一验收问题：当前代理拥有的 confirmed 父包可在同一事务写入恰好一个服务端定版的 rewrite 子包，并原样继承可信 citation、rotation、compliance 与 claim 事实；A/B/跨任务、未确认/损坏父链、事实错配、幂等冲突、并发 CAS 与数据库约束异常均 fail-closed，所覆盖失败路径无新增残留。

本结论只批准共享改稿持久化事务门，不批准最终 E2E、生产/PostgreSQL、真实服务器、模型调用、计费、部署或发布。

## 冻结文件

| 文件 | 期望 SHA256 | 实际 SHA256 | 结果 |
|---|---|---|---|
| `backend/app/services/content_daily_tasks.py` | `0079843C8DC1D3697C9D7E53659A409DEBAC99B8B551EA1A2FAF76D77AF27055` | 同左 | PASS |
| `backend/tests/test_content_daily_tasks.py` | `0F336262F5CE7801E7B376DED92AAAFA9211C62A830F918FA83C9759F9079CD8` | 同左 | PASS |
| `backend/app/schemas.py` | `1D675703E35B7F7BF952CD6A8FDC3C4DDE5AC5F05B45E99128EEE1D7C31D11CF` | 同左 | PASS |
| `backend/app/api/routes/content_marketing.py` | `01DA6C438A7E2A2A02FDDE8532402A6F86E1859D5797E92A9B298127BBF6A8ED` | 同左 | PASS |
| `backend/app/services/matrix_revisions.py` | `129CFD19C631197130D1F5301E1A461637390C0A379AF336FA1F2A09E27E3369` | 同左 | PASS |
| `backend/uv.lock` | `7FE3F3B8D5192B213E79050E796C7FF59D05DD1300AE1CDFAF45B9A28129DDAA` | 同左 | PASS |

独立 QA 入口：`qa/test_be_core_revision_persistence_gate.py`，SHA256 `FBD9D4D6BE55DF00A97250241D8A5A374114826C7361E8C104D4CF42856C2810`。

## 独立契约核对

| 编号 | 失败条件 | 实际证据 | 结果 |
|---|---|---|---|
| QA-NEXT-REV-PERSIST-001-A | A/B 或跨 task 可看到/写入他方父包 | 所有权查询先于写入；负责人动态反例返回 404，数据库全表快照不变 | PASS |
| QA-NEXT-REV-PERSIST-001-B | 非 confirmed、缺 `confirmed_at`、target 未完成或损坏父链仍可写入 | 服务端校验 task/target/confirmed/confirmed_at；状态、identity、playbook、日期与父链损坏动态反例均 409 且零写入 | PASS |
| QA-NEXT-REV-PERSIST-001-C | 客户端决定子版本，或 `expected_parent_version` 未用于 CAS | `expected_parent_version` 只与父版本比较；CAS 条件锁定父包归属/版本/confirmed，子版本仅由服务端 `parent_version + 1` 生成 | PASS |
| QA-NEXT-REV-PERSIST-001-D | 同键同指纹不稳定，或同键异指纹产生副作用 | 同键同指纹返回同一子包且全表不变；同键异指纹返回 `CONTENT_IDEMPOTENCY_CONFLICT` 且全表不变 | PASS |
| QA-NEXT-REV-PERSIST-001-E | 同键并发、不同键 CAS 竞争或约束异常留下输家残留 | 动态用例验证各自仅一个子包；CAS 输家和约束异常后无多余 package/idempotency/citation/rotation/claim 行 | PASS |
| QA-NEXT-REV-PERSIST-001-F | citation/rotation/compliance/claim 被重算、错绑或截断 | 子包逐字段复制候选 content/compliance/citation/claim；rotation 逐字段复制父记录；`similarity_json={}`，持久化函数未调用指纹/相似度计算入口 | PASS |
| QA-NEXT-REV-PERSIST-001-G | 事务路径触发 Script/VideoTask/模型/计费/发布 | 独立静态反向入口未发现 Script/VideoTask、队列、HTTP/模型或发布调用；运行配置为 mock 模型且未连接外部服务 | PASS |

## 执行证据

所有数据库测试均在保留的 QA 后端副本中执行，工作目录为 `qa/runtime-revision-persistence-20260803/backend`；该副本自己的 `tests/conftest.py` 将 SQLite 指向副本内 `.local/test.db`。

| 命令/范围 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| 独立 QA：`python -m pytest -q qa/test_be_core_revision_persistence_gate.py` | 冻结、CAS、幂等、继承、零外部副作用断言全绿 | `5 passed in 0.84s`（格式修正后的最终复跑） | 0 |
| 负责人八项：`pytest -q tests/test_content_daily_tasks.py -k revision_result` | 八项全部通过 | `8 passed, 35 deselected in 9.22s` | 0 |
| 相关合并：`content_daily_tasks + content_marketing_contract + matrix_revisions + 独立QA` | 事务、契约、纯结果与 QA 一起通过 | `116 passed in 42.88s` | 0 |
| 隔离后端全量：副本根目录 `pytest -q` | 无既有后端回归 | `225 passed in 56.98s` | 0 |
| Ruff：显式使用 QA 副本 `pyproject.toml`，检查服务、负责人测试、Schema、路由、纯改稿服务、独立 QA 共 6 文件 | 无 lint 缺陷 | `All checks passed!` | 0 |
| 格式：显式使用同一配置检查上述 6 文件 | 全部已格式化 | `6 files already formatted` | 0 |

pytest 仅报告现有 `python-jose` 使用 `datetime.utcnow()` 的弃用警告和独立静态入口的 pytest-asyncio 配置警告；均未造成失败，本门未修改依赖或业务源码。

## 数据库隔离与保留现场

- 启动数据库用例前，只读核对到两个无参数、CPU 不增长的 Python 进程；命令行不含 pytest，因此不存在并行 pytest 使用者。
- 默认库 `backend/.local/test.db` 的 UTC 最后写入时间在各轮前后始终为 `2026-08-03T02:39:49.8570789Z`，未被本门使用。
- 保留副本：`qa/runtime-revision-persistence-20260803`。
- 收口时副本共 199 个文件、4,194,350 字节；其中测试库为 `qa/runtime-revision-persistence-20260803/backend/.local/test.db`，921,600 字节，UTC 最后写入 `2026-08-03T04:03:45.0583541Z`。
- 按指令未删除副本、测试库或 pytest 临时证据。

## 风险与下一门

- 本门未连接生产/PostgreSQL、服务器、付费模型或计费服务，也未部署或发布。
- 最终 E2E 没有在本 Ticket 中执行；继续保持 `BLOCKED_BY_GATE`，解除条件为项目经理明确下发最终 E2E Ticket、指定本地替身与独立数据库边界。
- `LOCK-AI-101-QA` 由项目经理决定 KEEP/RELEASE；QA 不自行释放。
