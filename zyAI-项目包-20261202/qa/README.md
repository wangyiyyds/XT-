# TKT-AI-101-QA 独立验收入口

本目录是 `LOCK-AI-101-QA` 的唯一写入范围。所有业务源码均只读；本目录中的状态表示当前门禁可执行性，不等同于产品通过或失败。

## 执行

在项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\qa\run_baseline.ps1
```

仅校验追踪矩阵、链接入口字段和重复测试 ID（不运行后端/前端基线）时：

```powershell
powershell -ExecutionPolicy Bypass -File .\qa\run_baseline.ps1 -MatrixOnly
```

入口会先校验追踪矩阵的测试编号唯一、状态合法、执行入口非空，再运行：

1. 后端全量 `pytest -q`
2. 前端 `pnpm run typecheck`

当前恢复单元只复跑基线并更新门禁快照，不执行构建、浏览器响应式、付费模型、生产数据库、部署或真实平台发布。

## 状态含义

- `READY_BASELINE`：已有本地只读基线入口，本轮可执行。
- `BLOCKED_BY_GATE`：对应开发或 UI 门尚未交付；不是测试失败。
- `PASS_BASELINE`：仅表示记录所述基线命令通过，不代表首批功能验收完成。
- `PASS_GATE`：指定最小开发门已独立通过；后续共享接线或集成条件仍按该行放行条件追踪。
- `REVISE_PENDING`：已发现材料性缺口并退回，等待负责人提交新冻结 SHA；不是计划完成。

当前恢复证据见 `BASELINE_20260801.md`，首轮历史证据保留在 `BASELINE_20260730.md`，需求—接口—测试映射见 `TRACEABILITY_MATRIX.md`。

2026-08-02恢复后三门证据见`REVIEW_RESUME_GATES_20260802.md`：BE-CORE保持Python 3.11兼容环境阻塞；BE-GEN VIDEO-HANDOFF使用标准库动态入口复验；FE幂等原子写使用冻结哈希与标准库源码门复核，未安装缺失依赖。

环境恢复后的R2独立复核见`REVIEW_RESUME_GATES_R2_20260802.md`：BE-CORE PACKAGE-READ与BE-GEN新父链已动态通过；FE仅保留当前真实页面三宽证据一条`REVISE`。

FE真实本地三宽材料的独立复核见`REVIEW_FE_RUNTIME_R3_20260802.md`：文件SHA、测量JSON、真实页面身份、PACKAGE-READ未接线及锁哈希均核对通过，但375/428原图存在被`overflow-x: clip`掩盖的可见裁切，保持唯一`REVISE`。
裁切最小修订后的新证据独立复核见`REVIEW_FE_RUNTIME_R4_20260802.md`：只使用R4新六图/JSON与新源码SHA，375/390/428的create/partial可见文字、scroll/client、内部溢出、底栏与44px恢复热区均通过；幂等、typecheck、997-module build、锁哈希及PACKAGE-READ未接线同步复核，最终`APPROVE`仅限本响应式门。
PACKAGE-READ前端下一门最小入口为`test_fe_package_read_gate.py`：交付前应明确失败在未接线/缺运行材料；交付后同一入口核对task `not_loaded/null`、包级真实citation、版本平铺、A/B/404/fail-closed、加载/空/失败/partial及375/390/428证据。
PACKAGE-READ前端交付后的独立复核见`REVIEW_FE_PACKAGE_READ_20260803.md`：原2个预期失败已关闭，自动门、构建与三宽通过；但节点身份版本ID与嵌套身份快照ID不一致仍被解析器接受，保留唯一`REVISE`及动态反例`test_fe_package_read_identity_mismatch.mjs`。
PACKAGE-READ唯一身份版本错配修订复验见`REVIEW_FE_PACKAGE_READ_R2_20260803.md`：共享`parseNode`现同时保护列表与详情，QA两条动态反例、负责人19项、既有32项、typecheck/build及锁哈希均通过，最终`APPROVE`。
BE-CORE Gate 3改稿预检API独立复核见`REVIEW_BE_CORE_REVISION_PREFLIGHT_20260803.md`：权限/归属、父链、状态、confirmed_at、类型和额外字段均fail-closed，重复结果稳定且全表零新增，响应固定`persisted/queued/generated=false`与`child_package_id=null`；唯一结论`APPROVE`仅限预检。
BE-GEN可信轮换输出独立复核见`REVIEW_BE_GEN_TRUSTED_ROTATION_20260803.md`：候选/历史严格字段、认证agent、淘汰顺序、无候选、正文伪造、真实citation generation绑定、旧入口`rotation=None`及`persistence_facts`与模型字段映射均通过；最终`APPROVE`仅限纯输出，共享落库保持下一门。
BE-CORE可信轮换共享事务持久化复核见`REVIEW_BE_CORE_ROTATION_PERSISTENCE_20260803.md`：每个新package恰好写一条原样可信`ContentRotationRecord`；rotation缺失、A/B/task/identity/date错配、非attempt、人工复核、重复完成与约束异常均fail-closed且零残留，最终`APPROVE`仅限该共享事务门。
FE revision-preflight R2独立复核见`REVIEW_FE_REVISION_PREFLIGHT_R2_20260803.md`：冻结响应/回显严格校验、403授权清场、404/409/422、重复、弱网保留、禁止成功副作用文案及375/390/428三宽44px均通过；最终`APPROVE`仅限前端只读预检接线。
BE-CORE内容包人工确认API独立复核见`REVIEW_BE_CORE_PACKAGE_CONFIRM_20260803.md`：严格空体、当前代理/任务/成功target、succeeded/partial、服务端一次性时间、并发重放、权限隐藏及状态/时间/合规/父链反例均通过；最终`APPROVE`仅限人工确认。
FE人工确认接线独立复核见`REVIEW_FE_PACKAGE_CONFIRM_20260803.md`：严格空`{}`、partial/succeeded+成功target+review-ready开放条件、服务端完整详情、无乐观更新、单pending、A/B/task/package迟到、401/403清场、404/409/422/500/弱网与重读恢复均通过；负责人30+26+19+32项、QA 31项、严格typecheck、998-module隔离构建及项目经理补充三宽测量全绿，最终`APPROVE`仅限该前端接线。
2026-08-03测试版全量基线见`BASELINE_TEST_RELEASE_20260803.md`：取得`LOCK-AI-101-TEST-DB`并排除共享SQLite并发污染后，当前快照后端217 passed、Ruff规则全绿、前端严格typecheck和998-module隔离构建通过；后端全目录格式检查仍有26个既有文件需格式化，两个历史QA入口锁定旧前端契约而漂移，未伪造全绿。下一测试版的视频交接API、可信改稿结果、前端版本树、共享改稿持久化和最终E2E统一追踪见`NEXT_TEST_VERSION_GATES_20260803.md`，建档时均为`BLOCKED_BY_GATE`。
2026-08-03冻结三门独立复验：BE-CORE视频交接只读API见`REVIEW_BE_CORE_VIDEO_HANDOFF_API_20260803.md`，FE账号版本树及三宽见`REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md`，BE-GEN可信类型化改稿纯结果见`REVIEW_BE_GEN_REVISION_RESULT_20260803.md`；三门分别`APPROVE`。

2026-08-03 BE-CORE共享改稿持久化独立复验见`REVIEW_BE_CORE_REVISION_PERSISTENCE.md`与`test_be_core_revision_persistence_gate.py`：冻结事实精确匹配，独立5项、负责人8项、相关合并116项、QA副本隔离全量225项及Ruff/格式均通过，默认`backend/.local/test.db`未写；结论`APPROVE`仅限共享事务门，最终E2E仍等待明确Ticket。

2026-08-03最终本地E2E启动后发现唯一`REVISE`：可信改稿持久化只有服务层入口，无认证`POST /revisions`及业务调用者，不能把预检+直接服务调用冒充HTTP闭环。证据见`REVIEW_MATRIX_DAILY_E2E.md`、`test_matrix_daily_e2e_contract_gap.py`与`evidence/TKT-AI-101-E2E/manifest.json`；当前Blocked，等待BE-CORE“本地mock可信执行+POST /revisions”Review冻结SHA。

2026-08-03 BE-CORE修订后最终本地E2E恢复并`APPROVE`：六份新冻结SHA匹配，真实ASGI `POST /revisions`闭环3项、端点/事务16项、相关22项、FE版本树/确认31/预检6及三宽JSON复核全部通过。当前报告与最终manifest仍使用`REVIEW_MATRIX_DAILY_E2E.md`和`evidence/TKT-AI-101-E2E/manifest.json`；新QA SQLite保留，默认`backend/.local/test.db`全程禁用且未作为证据。

BE-GEN合规纯服务、FE只读底座与BE-CORE任务创建/幂等/归属快照的独立审查结论见 `REVIEW_GATES_20260801.md`；该记录不放行后续生成执行、模型、真实发布、三宽运行时或构建门。

BE-GEN结构化内容包纯服务的独立复核及R2修正复验见 `REVIEW_BE_GEN_GENERATION_20260801.md`；当前结论为 `REVISE`，最小失败入口为 `qa/test_matrix_generation_review.py`（同段多风险类型不可被单一已验证类型遮蔽）。

BE-CORE queue/retry 幂等与 checkpoint 恢复的独立复核见 `REVIEW_GATES_20260801.md` D 节；当前结论为 `APPROVE`，仅放行排队/检查点重试服务，不放行工作器、模型、内容包/引用、发布、端到端或构建门。
