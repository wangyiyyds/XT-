# TKT-AI-101-QA 下一测试版五门追踪

> **执行边界：** 本文是QA门禁计划与失败口径。视频交接API、可信改稿结果、前端版本树、共享改稿持久化及最终本地E2E均已取得独立证据；只允许本地替身、一次性测试库和QA证据，禁止生产、付费模型、计费、部署与发布。

## 门禁总表

| 测试编号 | 门 | 当前状态 | 唯一负责人交付依赖 | QA证据入口 |
|---|---|---|---|---|
| `QA-NEXT-VIDEO-API-001` | 视频交接只读API | `PASS_GATE` | BE-CORE四份冻结SHA已独立复验 | `qa/test_be_core_video_handoff_api_gate.py`、`qa/REVIEW_BE_CORE_VIDEO_HANDOFF_API_20260803.md` |
| `QA-NEXT-REV-RESULT-001` | 可信改稿结果 | `PASS_GATE` | BE-GEN两份冻结SHA已独立复验 | `qa/test_be_gen_revision_result_gate.py`、`qa/REVIEW_BE_GEN_REVISION_RESULT_20260803.md` |
| `QA-NEXT-FE-VERSION-TREE-001` | 前端版本树 | `PASS_GATE` | FE三份冻结SHA及package/lock哈希已独立复验 | `qa/test_fe_package_version_tree_gate.mjs`、`qa/fe_package_version_tree_measurements.json`、`qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md` |
| `QA-NEXT-REV-PERSIST-001` | 共享改稿持久化 | `PASS_GATE` | BE-CORE六份冻结事实已在QA保留副本独立复验 | `qa/test_be_core_revision_persistence_gate.py`、`qa/REVIEW_BE_CORE_REVISION_PERSISTENCE.md` |
| `QA-NEXT-E2E-001` | 最终E2E | `PASS_GATE` | 六份BE-CORE新冻结SHA精确匹配，运行时认证`POST /revisions`已完成独立HTTP闭环 | `qa/test_matrix_daily_e2e.py`、`qa/evidence/TKT-AI-101-E2E/manifest.json`、`qa/REVIEW_MATRIX_DAILY_E2E.md` |

五门路径均为实际独立证据；最终E2E仅批准本地替身与隔离SQLite事实闭环，不扩大到生产、模型、计费、部署或发布。

## 1. QA-NEXT-VIDEO-API-001 视频交接只读API

验收问题：当前代理读取已确认包的视频交接意图时，是否只返回服务端可信的`requires_script_plan`事实，并保持Script、VideoTask、模型、计费、发布及全表行数零变化？

失败条件：

- 未登录未返回401，或A/B代理、跨task/package未隐藏为404。
- 非`confirmed`、缺`confirmed_at`、非成功task/target、身份/父链/citation/合规事实错配未409 fail-closed。
- 响应接受客户端身份/状态字段、包含未冻结额外字段，或把`requires_script_plan`冒充为已存在/已核验ScriptPlan。
- 重复读取不稳定，或任何读取产生Script、VideoTask、模型、计费、发布及其他表新增/更新。

负责人交付后命令：

```powershell
backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_content_daily_tasks.py -k video_handoff
backend\.venv\Scripts\python.exe -m pytest -q qa/test_be_core_video_handoff_api_gate.py
```

## 2. QA-NEXT-REV-RESULT-001 可信改稿结果

验收问题：四类改稿纯服务是否只从已确认父包和服务端可信引用/轮换/合规事实生成不可变子结果，且不持久化、不排队、不调用模型？

失败条件：

- `condense/stronger_hook/audience_resonance/refresh`任一类型缺失、非法类型被接受，或客户端正文/身份/引用/合规字段成为事实来源。
- A/B代理父包可串用，parent/task/target/identity/playbook/date任一错配未fail-closed。
- 子结果覆盖父包、引用丢失或generation_id错绑、轮换事实伪造，或`refresh`绕过无证据高风险主张/合规阻止。
- 同输入输出不稳定，或纯服务产生数据库、队列、模型、计费、视频、发布副作用。

负责人交付后命令：

```powershell
backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_matrix_revisions.py
backend\.venv\Scripts\python.exe -m pytest -q qa/test_be_gen_revision_result_gate.py
```

## 3. QA-NEXT-FE-VERSION-TREE-001 前端版本树

验收问题：前端是否仅由现有包列表的账号、版本和父链构建树，并在A/B切号、损坏父链、迟到响应、弱网和三宽下fail-closed？

失败条件：

- 跨matrix identity合并、父包跨task/target/identity、循环/孤儿/重复版本未停止展示。
- A/B切号或task/package迟到响应写回当前树；弱网清掉最近一次安全只读树或显示虚假成功。
- 列表节点冒充详情citation/content事实，或任务级`not_loaded/null/null`边界回归。
- 375/390/428任一横向溢出、正文/树节点被底栏遮挡、关键展开/恢复/确认热区小于44px。

负责人交付后命令：

```powershell
node frontend/scripts/test-package-version-tree.mjs
node qa/test_fe_package_version_tree_gate.mjs
```

## 4. QA-NEXT-REV-PERSIST-001 后续共享改稿持久化

验收问题：共享服务是否在同一事务恰好写入一个不可变子包及其原样citation/rotation/compliance/claim事实，并对重复、并发与约束异常零残留？

失败条件：

- 非confirmed父包、A/B、task/target/identity/playbook/date、类型、父链或纯结果事实错配未fail-closed。
- 子包覆盖父包或复用错误版本；citation generation_id、轮换决策、合规/claim事实未逐字段原样落盘。
- 同一幂等意图重复/并发产生多个子包，或数据库约束异常留下任意包/citation/rotation/claim残留。
- 事务成功前声称queued/generated/published，或触发模型、计费、视频、发布。

负责人交付后命令：

```powershell
backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_content_daily_tasks.py -k revision
backend\.venv\Scripts\python.exe -m pytest -q qa/test_be_core_revision_persistence_gate.py
```

## 5. QA-NEXT-E2E-001 最终E2E

验收问题：在本地替身和一次性测试库内，A/B代理能否从任务创建、包读取、人工确认、改稿预检/持久化到视频交接意图完成事实一致闭环，同时生产/模型/计费/发布保持不可达？

失败条件：

- A/B任一步可越权读取/确认/改稿/视频交接，或身份、规则、知识revision、真实citation和版本父链发生串联。
- create/queue/retry/confirm/revision重复与未知网络结果不幂等，弱网/断网恢复产生重复写入或虚假成功。
- 无证据高风险主张未阻止，合规阻止可被改稿绕过，或引用/轮换事实与落库不一致。
- 375/390/428任一加载、空、失败、partial、confirmed、版本树或恢复状态溢出/遮挡/热区不足44px。
- 测试触碰生产地址、真实账号、付费模型、计费、部署、上传或发布；发现任一即停止并BLOCK。

全部依赖解除后命令：

```powershell
backend\.venv\Scripts\python.exe -m pytest -q qa/test_matrix_daily_e2e.py
node qa/test_fe_package_version_tree_gate.mjs
```

## 共用证据字段

每门报告必须记录：执行环境与版本、冻结文件SHA、命令、预期、实际、退出码、A/B主体、幂等/重复、合规与零副作用断言；前端门另附375/390/428结构化测量与截图哈希。未执行项写明解除条件，不以静态扫描代替真实接口或浏览器门。
