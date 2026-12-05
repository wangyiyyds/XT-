# TKT-AI-101-QA / QA-SCRIPT-DRAFT-001 独立复验

## R1 最小复验（最新）

### 唯一结论

**APPROVE**

原唯一REVISE已按冻结R1关闭：`_verified_script_draft_handoff`现在重新读取并核验真实Topic归属，且对同一 `script_id` 的全部包反向链接做唯一性检查，不再先按当前代理过滤。全新隔离SQLite中，`reverse_package`与`topic_owner`两个原失败节点均返回409且全表零变化；其余7个独立节点及33项负责人聚焦门继续全绿。

本APPROVE仅批准BE-CORE-SCRIPT-DRAFT-R1冻结服务端门；不放行前端Gate05、PostgreSQL、生产、模型、计费、部署或真实发布。

### R1 冻结输入与隔离

| 冻结文件 | SHA256 | 结果 |
|---|---|---|
| `backend/app/services/content_daily_tasks.py` | `47C446867F890DB70642C8F493B588513317FB3A1FF9CC91AE2502F0469F9967` | MATCH |
| `backend/tests/test_content_daily_tasks.py` | `3F1E86C20AC12D7805E76F92D25E2211F883F9F1DBCAD13712CC93287C06BD01` | MATCH |
| `backend/app/schemas.py` | `D6E5A2B944DE6A8FF49F846E7D85301BB948797BED43342E51E6288C71C81CB8` | MATCH |
| `backend/app/api/routes/content_marketing.py` | `E6AC500BCED1777330E6F239D5D4F7BC26E654D411583D50CF5B0FDC168E77C4` | MATCH |
| `backend/app/services/matrix_script_draft_handoff.py` | `0D19D10E06B8723C141DBEB96C47779028C0F3ED9BBA5080992CFCB1D20012E8` | MATCH |
| `backend/tests/test_matrix_script_draft_handoff.py` | `6E72AF598275EBF20B989943AD977B5D3A06FE8340BAF178F146FEAD3BCC4CDB` | MATCH |

- 新隔离根：`C:\Users\Administrator\AppData\Local\Temp\zhiying-qa-script-draft-r1-20260803-r2`，190文件、3,684,756 bytes；保留现场。
- 隔离SQLite：651,264 bytes，SHA256=`E4C362C0A3C81C7BEA421B311519D441A48BACC37220837357CB69C91F5B64A4`。
- 创建副本时明确未复制 `.local`；未读取、写入、复制、恢复或删除权威 `backend/.local/test.db`。
- 独立入口保持 `qa/test_script_draft_handoff_gate.py`，SHA256=`BC0C19B32738AAF12A9CC3638A20F4D03A4763B308BE3457365EC307A2AED171`。

### R1 命令与实际

| 顺序 | 入口 | 预期 | 实际 | 退出码 |
|---:|---|---|---|---:|
| 1 | 独立 `reverse_package` + `topic_owner` | 两节点均409且全表零变化 | `2 passed, 37 warnings in 4.85s` | 0 |
| 2 | 其余7个独立节点 | 严格请求、逐字映射、幂等/并发、其余损坏链及confirmed复用无回归 | `7 passed, 85 warnings in 8.50s` | 0 |
| 3 | `test_matrix_script_draft_handoff.py` + `test_content_daily_tasks.py -k script_draft_handoff` | R1负责人聚焦门全绿 | `33 passed, 49 deselected, 167 warnings in 17.03s` | 0 |

本轮未重复后端全量、Ruff/格式或其他已冻结门；两份R1变更文件的负责人聚焦测试已覆盖新增分支。警告仍仅来自 `python-jose datetime.utcnow()` 弃用提示。

### R1 逐项结果

- 原失败一：跨代理包错误反向链接同一Script，实际409且请求前后全表行数/内容完全相同。
- 原失败二：真实Topic实体归属被破坏，实际409且请求前后全表行数/内容完全相同。
- 其余损坏链：ScriptPlan、Conversation、citation、parent与identity继续fail-closed。
- 正常事实：标题/正文逐字映射、占位、identity平台、同键重放、异键并发收敛、confirmed Script复用及VideoTask=0继续通过。
- 边界：未连接PostgreSQL、生产、外网、真实账号、模型/付费、计费、部署、上传或发布。

### R1 MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / QA-SCRIPT-DRAFT-R1
status: Review
progress: APPROVE；原reverse_package/topic_owner两节点2 passed且均409/全表零变化；其余独立7 passed；负责人聚焦33 passed。
files_touched: qa/REVIEW_SCRIPT_DRAFT_HANDOFF_20260803.md；qa/evidence/TKT-AI-101-SCRIPT-DRAFT/manifest.json（独立入口内容未变）
tests_run: 2 + 7个独立节点、33项负责人聚焦门；未重复后端全量或其他冻结门。
evidence: 六份R1业务SHA匹配；独立入口SHA=BC0C19B32738AAF12A9CC3638A20F4D03A4763B308BE3457365EC307A2AED171；隔离SQLite SHA=E4C362C0A3C81C7BEA421B311519D441A48BACC37220837357CB69C91F5B64A4。
risks_or_blockers: 本门无阻断项；未测PostgreSQL/生产/真实模型/计费/部署/发布，均不在授权范围。
decision_needed: 最终唯一APPROVE。
next_action: 提交更新报告、manifest及完整SHA后停Review，等待项目经理下一门。
```

## R0 历史结论（已由项目经理接受为REVISE）

## 唯一结论

**REVISE**

`backend/app/services/content_daily_tasks.py` 的 `_verified_script_draft_handoff` 未完整核验既有Script的反向归属链：

1. 反查 `MarketingContentPackage.script_id` 时先限定 `agent_id == 当前代理`，会隐藏其他代理损坏包对同一Script的反向链接。
2. 已核验Script与Conversation的ID、agent和topic字段，但未重新读取并确认真实 `Topic.id/topic.agent_id` 属于当前代理。

两个独立动态反例均期望409且全表零变化，实际均返回200 `script_draft_ready`，并各新增1条 `content_idempotency_records`；因此不满足“A/B及损坏topic/包反向链fail-closed且零写”。这是一条共同根因的最小REVISE，不扩展到前端、模型、视频任务、PostgreSQL或生产。

## 环境、隔离与冻结输入

- Windows；CPython `3.12.10`；pytest `8.3.5`；Ruff `0.9.10`。
- 隔离根：`C:\Users\Administrator\AppData\Local\Temp\zhiying-qa-script-draft-20260803-r1`，194文件、3,671,019 bytes；保留现场。
- 隔离SQLite：`backend/.local/test.db`位于上述临时根，647,168 bytes，SHA256=`5BCB73C636A809CFA33A42D06F2A519CDA0EC7B2AFFFE60D8F2794B846DEA707`。
- 副本只复制 `app/tests/alembic/pyproject.toml/alembic.ini/uv.lock`；复制前确认副本不存在 `.local/test.db`。未读取、写入、复制、恢复或删除权威 `backend/.local/test.db`。
- 普通进程列表可见两个自03:39运行的Python进程；系统拒绝读取其命令行。本门全部使用独立临时根和独立SQLite，不与其共享测试数据库。

| 冻结文件 | SHA256 | 结果 |
|---|---|---|
| `backend/app/schemas.py` | `D6E5A2B944DE6A8FF49F846E7D85301BB948797BED43342E51E6288C71C81CB8` | MATCH |
| `backend/app/services/content_daily_tasks.py` | `6B46BF632D1E062C78CBD0E5D49DA7798D2E8F52E3E89543A347E51BB74E2C67` | MATCH |
| `backend/app/api/routes/content_marketing.py` | `E6AC500BCED1777330E6F239D5D4F7BC26E654D411583D50CF5B0FDC168E77C4` | MATCH |
| `backend/tests/test_content_daily_tasks.py` | `EE7A3B2DFD029EEDEFD75B0D500D7F55A3BABF04472F1F1CFEC225718C6B127D` | MATCH |
| `backend/app/services/matrix_script_draft_handoff.py` | `0D19D10E06B8723C141DBEB96C47779028C0F3ED9BBA5080992CFCB1D20012E8` | MATCH |
| `backend/tests/test_matrix_script_draft_handoff.py` | `6E72AF598275EBF20B989943AD977B5D3A06FE8340BAF178F146FEAD3BCC4CDB` | MATCH |

独立入口：`qa/test_script_draft_handoff_gate.py`，SHA256=`BC0C19B32738AAF12A9CC3638A20F4D03A4763B308BE3457365EC307A2AED171`。

## 命令、预期与实际

| 入口 | 预期 | 实际 | 退出码 |
|---|---|---|---:|
| 隔离副本 `pytest -q tests/test_qa_script_draft_handoff_gate.py` | 9个独立节点全绿 | `7 passed, 2 failed, 122 warnings in 11.22s` | 1 |
| 两个失败节点最小重放 | 均409且零写 | `2 failed, 37 warnings in 4.79s`；均为200且幂等表+1 | 1 |
| `test_matrix_script_draft_handoff.py` + `test_content_daily_tasks.py -k script_draft_handoff` | 负责人专项通过 | `31 passed, 49 deselected, 134 warnings in 12.47s` | 0 |
| `test_matrix_video_handoff.py` + `test_content_marketing_contract.py` | 相关契约无回归 | `66 passed in 1.48s` | 0 |
| 六冻结文件+独立入口 Ruff | 规则和格式通过 | `All checks passed`；`7 files already formatted` | 0 |

第三方警告均来自 `python-jose` 的 `datetime.utcnow()`弃用提示，不影响本门断言。本门没有为了单一缺陷重复后端全量或前端门。

## 九项验收与逐项行数

| # | 验收项 | 实际结果 |
|---:|---|---|
| 1 | 严格空请求、401、缺键、伪造身份/topic/script/status/publish字段 | 401/422符合契约；失败前后全表行数与内容均0变化。 |
| 2 | A/B、跨task/package隐藏 | 正向越权均404且0变化；但损坏的跨代理反向包链接被当前代理过滤隐藏，重查实际200、`content_idempotency_records +1`。 |
| 3 | confirmed、真实citation、parent/identity/topic链 | 正常confirmed与真实citation通过；纯函数parent/identity/topic反例fail-closed；真实Topic行归属损坏后重查实际200、`content_idempotency_records +1`。 |
| 4 | 标题与每段正文逐字且只一次进入旁白；占位与平台 | 标题及两段正文逐字相同、scene数等于正文段数；画面=`待补充`、文字叠加空、配乐=`待选择`、平台=`wechat`，通过。成功写入：Conversation +1、Script +1、关联包数保持1、VideoTask +0。 |
| 5 | 同键重放、异键并发收敛 | 同键重放全表0变化；不同键并发两响应同一script_id，Conversation +1、Script +1、关联包恰好1、幂等记录 +2、VideoTask +0，无孤儿。 |
| 6 | 损坏Script/Conversation/topic/包反向链/ScriptPlan/citation | ScriptPlan、Conversation与citation损坏均409且0变化；parent/identity纯链反例拒绝；topic实体归属和跨代理包反向链接两项失败如上。 |
| 7 | 已有confirmed Script返回confirmed态、VideoTask=0 | 返回同一script_id、`script_confirmed_ready`、`requires_script_plan=false`；Conversation/Script/包行数+0，幂等记录+1，VideoTask保持0。 |
| 8 | 模型、queue、计费、部署、发布不可达 | 独立成功路径安装provider与video dispatch失败哨兵仍通过；响应固定未queued/generated/video-task，VideoTask行数+0；未连接外部或生产。 |
| 9 | 负责人专项、必要回归、Ruff/格式 | 负责人31项与相关66项全部exit 0；Ruff/格式全绿。 |

## 根因与唯一最小修订

失败均发生在 `_verified_script_draft_handoff`：

- 该函数只查询 `Script(agent_id)` 与 `Conversation(agent_id, topic_id)`，没有查询 `Topic(id, agent_id)`。
- `reverse_package_ids` 查询包含 `MarketingContentPackage.agent_id == agent_id`，导致“其他代理的包错误指向当前Script”在比较前被过滤掉。

唯一最小修订：在同一既有Script验证函数中补齐真实Topic归属核验，并对同一 `script_id` 的**全部**包反向链接做唯一性检查（不能先按代理过滤）；把上述两个独立反例加入负责人测试。期望修订后两节点均409、全表零变化，且本报告现有7个通过节点、负责人31项、相关66项继续全绿。

## 未测风险与边界

- 仅在隔离SQLite验证；未连接PostgreSQL、生产、真实账号或外网。
- 未执行前端、真实模型/付费、计费、部署、上传或发布。
- 未运行后端全量；缺陷已由最小动态反例稳定复现两次，继续扩大测试不改变本门REVISE。
- 未修改backend/frontend/design/deploy及依赖；临时隔离根按非关键现场保留，未清理。

## MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / QA-SCRIPT-DRAFT-001
status: Review
progress: REVISE；独立门7 passed/2 failed。跨代理反向包链接和Topic实体归属损坏均被误报200 script_draft_ready，并各新增1条幂等记录；其余严格请求、逐字映射、幂等/并发、损坏链、confirmed返回和零VideoTask通过。
files_touched: qa/test_script_draft_handoff_gate.py；qa/REVIEW_SCRIPT_DRAFT_HANDOFF_20260803.md；qa/evidence/TKT-AI-101-SCRIPT-DRAFT/manifest.json
tests_run: 独立7 pass/2 fail；最小复现2 fail；负责人31 pass；相关66 pass；Ruff/格式exit 0。
evidence: 六份冻结SHA匹配；独立入口SHA=BC0C19B32738AAF12A9CC3638A20F4D03A4763B308BE3457365EC307A2AED171；隔离SQLite SHA=5BCB73C636A809CFA33A42D06F2A519CDA0EC7B2AFFFE60D8F2794B846DEA707；manifest见本门evidence目录。
risks_or_blockers: 既有Script反向归属链未完整fail-closed；默认test.db未接触，生产/PostgreSQL/模型/计费/部署/发布未执行。
decision_needed: 唯一REVISE——在_verified_script_draft_handoff补真实Topic归属和不带agent预过滤的全量包反向唯一性校验，并加入两个负责人反例。
next_action: 报告提交后停Review；等待BE-CORE最小修订冻结SHA，再只复验2个失败节点及必要回归。
```
