# TKT-AI-101-QA / QA-RC1-AUDIT-R1

- 日期：2026-08-03（Asia/Shanghai）
- 审计方式：只读复核冻结报告、测试结果、测量/截图摘要及文件 SHA；本门未重跑测试、类型检查、构建或浏览器测量。
- 写入边界：仅本文件；其他 `qa` 文件及 `frontend/backend/design/deploy`、依赖全部只读。
- 默认测试库：未读取、写入、复制、恢复或删除 `backend/.local/test.db`。

## 重启恢复核验

- `AGENTS.md`：已核对智营程序员5职责仍为独立 QA、契约追踪、A/B 隔离、幂等/重试、合规反向测试、响应式证据与构建前验收；只改独立 `qa`，无部署、生产数据库、付费模型或真实发布权限。
- `Tickets.md`：`TKT-AI-101-QA / QA-RC1-AUDIT-R1` 为重启后唯一恢复的智营门；`LOCK-AI-101-QA-RC1-AUDIT-R1` 对本文件保持 `Exclusive / Active`，其他智营源码、测试入口、证据、依赖、构建及生产仍暂停或只读。
- 任务身份：task id=`019fbf07-7eb1-7a11-b9f1-1111c232b9bb`，标题=`智营程序员5`，cwd=`D:\商协会文档`，均与看板登记一致。
- 暂停点：恢复前本文件 SHA256=`3B3A535EB27B55550E357EA65D91F96F859E3FB2A64EAA6AA31E69E582FBDF04`，与项目经理登记值精确一致。
- 冻结证据：本报告引用的20份关键报告、独立入口、manifest、测量及 UI 审计文件均存在，实际 SHA256 与冻结值 `20/20` 匹配、漂移 `0`。

## 唯一结论

**RC1_READY（APPROVE）**

主票编号1—10的首批范围计数：`PASS=10`、`BLOCKED_BY_GATE=0`、`OUT_OF_SCOPE=0`。

旧唯一阻断第10项现已由三层直接证据共同关闭：后端能够从 confirmed 内容包创建或复用可追溯 Script 纯链；前端只接纳严格13字段服务端事实并按 draft/confirmed 状态进入编辑或视频准备入口；独立 QA 与 UI 三宽/失败恢复证据均已批准。该结论只放行 RC1 用户测试，不表示已创建 VideoTask、调用模型、计费、部署、上传或发布。

## 十项证据映射

| # | 主票首批验收项 | 状态 | 现有直接证据与判断 |
|---:|---|---|---|
| 1 | 通用矩阵日更流程及可启停、可复制的先霆教育预设 | PASS | `backend/tests/test_content_definitions_api.py`覆盖定义/预设；`qa/REVIEW_MATRIX_DAILY_E2E.md`证明本地隔离环境从创建、排队到内容包、确认、改稿的 HTTP 闭环；`qa/REVIEW_FE_RUNTIME_R4_20260802.md`保留 create/partial 三宽证据。 |
| 2 | 创作规则模板不可变版本、启停与历史引用 | PASS | `backend/tests/test_content_definitions_api.py`与`backend/tests/test_content_marketing_contract.py`覆盖不可变版本和非法字段；`qa/REVIEW_MATRIX_DAILY_E2E.md`证明任务及父子包保留实际 `playbook_version_id`。项目经理在主票中记录门禁3定向34项、当时全量66项通过。 |
| 3 | 矩阵账号定位、人设、语气、受众、栏目、CTA与平台关联 | PASS | `qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md`证明多账号按真实 target 展示、账号切换和迟到响应 fail-closed；`qa/REVIEW_MATRIX_DAILY_E2E.md`证明 A/B 隔离及父子包 `matrix_identity_version_id` 一致。 |
| 4 | 日更任务创建、排队、执行状态、失败原因、重试与结果追踪 | PASS | `backend/tests/test_content_marketing_contract.py`覆盖七态合法跳转与非法跳转拒绝；`qa/REVIEW_BE_CORE_SUCCESS_20260801.md`覆盖 attempt CAS、partial/compliance_blocked 及失败回滚；`qa/REVIEW_MATRIX_DAILY_E2E.md`覆盖 create/queue/retry 幂等与前端 loading/empty/failure/partial/弱网恢复。 |
| 5 | 结构化内容包及合规报告、真实引用清单 | PASS | `qa/REVIEW_BEGEN_R3_20260801.md`覆盖结构化结果、六类高风险主张和真实 citation 过滤；`qa/REVIEW_FE_PACKAGE_READ_R2_20260803.md`覆盖包级详情与任务级 `not_loaded/null/null` 边界；最终 E2E 证明父详情只返回真实命中 citation。 |
| 6 | 四类改稿生成子版本且不覆盖原稿 | PASS | `qa/REVIEW_BE_GEN_REVISION_RESULT_20260803.md`覆盖四类可信结果与合规重检；`qa/REVIEW_BE_CORE_REVISION_PERSISTENCE.md`覆盖服务端子版本、CAS、幂等、并发和零残留；`qa/REVIEW_FE_REVISION_EXECUTE_20260803.md`最终 R1 为 APPROVE，三项列表事实错配及 loading/三宽门已关闭。 |
| 7 | 轮换与防重复 | PASS | `qa/REVIEW_BE_GEN_TRUSTED_ROTATION_20260803.md`覆盖候选/历史严格事实、A/B 边界、淘汰顺序、无候选和真实 citation 绑定；`qa/REVIEW_BE_CORE_ROTATION_PERSISTENCE_20260803.md`证明每包同事务恰好一条可信轮换记录，重复和约束异常零残留。 |
| 8 | 合规、证据、知识片段、真实引用和人工确认分层保存 | PASS | `qa/REVIEW_BEGEN_R3_20260801.md`证明无证据风险主张 fail-closed；`qa/REVIEW_BE_CORE_PACKAGE_CONFIRM_20260803.md`证明严格空请求、服务端一次性 `confirmed_at`、重放/并发稳定和损坏事实409零变化；最终 E2E 证明改稿不能绕过合规且 citation 重新绑定真实 generation。 |
| 9 | 同主题多账号内容版本、父子版本与生成参数 | PASS | `qa/REVIEW_BE_CORE_REVISION_PERSISTENCE.md`证明父包不变、子版本由服务端决定并精确继承 citation/rotation/compliance/claim；`qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md`及`qa/fe_package_version_tree_measurements.json`证明父链、账号树、partial/blocked/weak 及375/390/428；R1执行门证明服务端子包刷新后才接纳。 |
| 10 | confirmed口播无损进入现有分镜/视频链路并保持版本、引用、代理归属 | PASS | 后端 `qa/REVIEW_SCRIPT_DRAFT_HANDOFF_20260803.md` 证明严格空请求下创建或复用同一代理所属的 Conversation/Script 并关联 confirmed 包，标题和各段正文逐字且仅一次进入旁白，真实 citation、parent/identity/topic 链可追溯；同键重放零新增、异键并发收敛为 Conversation=1/Script=1/关联包=1，损坏反向链 fail-closed，既有 confirmed Script 返回同一 `script_id`，且 VideoTask=0。前端 `qa/REVIEW_FE_SCRIPT_HANDOFF_20260803.md` 证明 POST `{}` 与 Idempotency-Key、严格13字段、A/B/迟到响应/弱网/401/403/404/409/422 边界，draft 只进入编辑、confirmed 只进入视频准备；R1 对旧 confirmed 快照的404/409/422均为0次重提、唯一重读。`design/TKT-AI-101-IMPLEMENTATION_AUDIT.md`批准 loading、失败恢复、375/390/428、44px与无横向溢出/固定遮挡。 |

## 冻结证据复核

原9项证据文件仍存在且本门只读核对，关键 SHA256 如下：

- `qa/REVIEW_MATRIX_DAILY_E2E.md`：`B1F6A42D44C3E9D2C681BB02717CA1A2AF31A8322E78A0548B35F1EA142C274E`
- `qa/REVIEW_FE_RUNTIME_R4_20260802.md`：`E73E9C23FC61315D9F747EC81FE8921D20643370BC388068A622F6202E2178FF`
- `qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md`：`B88B003F2A25ABD4FDA6476647311E85246CCCBC3D657D4F6008A2418D3B56F5`
- `qa/REVIEW_BE_CORE_SUCCESS_20260801.md`：`6D753E4A824A6FBDA9DC661B4F5CF1F9AE31E860A8331730BA352E14633B096D`
- `qa/REVIEW_BEGEN_R3_20260801.md`：`C19FDFB0CF6587A4B332C01F5A17043C11BF40F78DEE007B06925FC7F60C7A22`
- `qa/REVIEW_FE_PACKAGE_READ_R2_20260803.md`：`09569A5FCA28A70FC07A1616C5B097B9AFE031CE0582921555A501E54B64DB03`
- `qa/REVIEW_BE_GEN_REVISION_RESULT_20260803.md`：`2AB3CF966455987D5F85283E9B8ECE1A9636DB12E67D0A89197CA0A6BAE8C42A`
- `qa/REVIEW_BE_CORE_REVISION_PERSISTENCE.md`：`174766B47F44ADC4C92BBF9BFAF9BD9AAD039A12E9BFBC7F280D1B91181E015C`
- `qa/REVIEW_FE_REVISION_EXECUTE_20260803.md`：`1E3A1B1C722A3499323AD30AEB5A0C7AA92BB5B5B9DB8AC4FE2DF9BF34140A07`
- `qa/REVIEW_BE_GEN_TRUSTED_ROTATION_20260803.md`：`4AC57701D5AE2349988AD99EDB84A34E51A39F477797CF96037D0470C75428DA`
- `qa/REVIEW_BE_CORE_ROTATION_PERSISTENCE_20260803.md`：`5BDB313FDEF1F9B78ECE7BF430487B31148B8F517DED72D78CEA93AFBCA826CA`
- `qa/REVIEW_BE_CORE_PACKAGE_CONFIRM_20260803.md`：`C2085D278845720B15E42664CE1FF3F1A828D89091B525A7745D58C30DA2EA41`
- `qa/fe_package_version_tree_measurements.json`：`9DF2A51E13FFA2E38936B0721EDB56CDB8DDD9934487CD73A684550B8A59966B`

第10项新增直接证据：

- 后端 Script 纯链报告 `qa/REVIEW_SCRIPT_DRAFT_HANDOFF_20260803.md`：`7B96CFA08B2D7D8C21D8BCAAAC238A30585177D363074F45C8E22D2C963259EF`；独立入口：`BC0C19B32738AAF12A9CC3638A20F4D03A4763B308BE3457365EC307A2AED171`。项目经理在新隔离副本独立复跑9项通过。
- 前端严格13字段接线报告 `qa/REVIEW_FE_SCRIPT_HANDOFF_20260803.md`：`562D4F65F421480E5B952BB4D3F0331EADCDFC58FB519126B1E6F102B3D1131F`；独立入口：`7E0C5F79132124D5A2CDA749FEB5300096458C8DB4BED9E0CFEFB730A35F62FE`；manifest：`7EF6AD5080BB66F2C1D3797EF088AFD4892F1DD151DE5EDE71349E743FE636D7`。项目经理新鲜复跑独立70、负责人88、相关32+42+30+26+19+15、严格 typecheck 与998模块隔离构建，全部 exit 0。
- UI 审计 `design/TKT-AI-101-IMPLEMENTATION_AUDIT.md`：`6A3EA585BEB8E31EE821A35B534BDE327AFD66F2AE881CE5A60993D6395A3A39`；R1三宽错误态 JSON `qa/evidence/TKT-AI-101-FE-SCRIPT-HANDOFF/pm-verified-r1-responsive-measurements.json`：`981CBE137AEC340117911A3F4561105A573D10A3488BFF27BD21BE2DC3EDF85C`。

## 横向RC1门

- 响应式与可访问性：创建、partial、包读、确认、预检、版本树、改稿执行与 Script 交接均已有375/390/428结构化测量/截图证据。Script 交接 R1 的404/409/422分别覆盖375/390/428：主 POST 按钮为0、唯一重读按钮高44px、无横向溢出、视口外业务元素或 fixed 遮挡；loading/弱网状态保留禁用按钮及可访问状态播报。
- A/B、幂等、弱网、合规：最终 E2E、共享持久化、前端版本树、改稿执行及 Script 交接报告均有直接反向证据；未知结果同键重试、异指纹/并发收敛、迟到响应丢弃、401/403清场、损坏链与约束失败零残留已覆盖。
- 回归与构建：现有冻结证据包括隔离后端全量225项、相关 E2E/事务集合，以及前端必要回归、严格 typecheck 和998模块隔离构建；本门未重复执行。

## 授权外范围

以下能力仍为 `OUT_OF_SCOPE`，不计入上述10项产品缺陷或阻塞数量，也不得为取得 RC1 结论而启用：

- 生产部署、生产/PostgreSQL连接、服务器或线上配置变更。
- 真实平台账号授权、真实数据回流、上传及正式发布。
- 外部或付费模型、计费、真实视频生成与真实支付。

本次 `RC1_READY` 的失败边界仍然明确：服务端交接只创建或复用可追溯 Script/Conversation 纯链，前端只进入 Script 编辑或视频准备入口；VideoTask、模型、队列、计费、部署和发布均保持不可达。若用户测试要求启用上述授权外能力，必须另立 Ticket 和审批，不得沿用本报告放行。

## RC1交接

- 旧唯一阻断 `confirmed content package → verified ScriptPlan` 已关闭，无新的关键路径产品阻断。
- 建议下一动作：项目经理核验本报告 SHA 后批准首批 RC1 用户测试；真实账号、真实后端联调、生产、模型、计费、部署或发布仍须独立授权和门禁。
- 未测风险：本门未连接真实认证后端、生产/PostgreSQL、真实账号或模型；结论建立在已冻结的本地后端 API/服务层独立证据、前端契约反向门及 UI 测量证据上。

## MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / QA-RC1-AUDIT-R1
status: Review
progress: 已复核主票10项及原9项冻结证据；旧第10项阻断由后端Script纯链、前端严格13字段接线和QA/UI证据共同关闭。计数PASS=10、BLOCKED_BY_GATE=0、OUT_OF_SCOPE=0。
files_touched: qa/RC1_READINESS_20260803.md
tests_run: 无；本门按要求未重跑测试、typecheck、build或浏览器测量。
evidence: 恢复身份、Active单文件锁、cwd与暂停点SHA全部匹配；本报告引用的20份关键冻结证据20/20匹配。后端Script交接报告7B96CFA0...259EF及独立9项；前端接线报告562D4F65...D1131F、独立70/负责人88/相关回归/typecheck/998模块build；UI审计6A3EA585...3A39及三宽错误态JSON 981CBE13...F85C。
risks_or_blockers: 无RC1关键路径产品阻断。真实认证后端、生产/PostgreSQL、真实账号、模型/付费、计费、部署、上传和发布均未授权且未测，属于OUT_OF_SCOPE；VideoTask仍为0，不得把RC1放行表述为真实视频生成或发布。
decision_needed: APPROVE / RC1_READY。
next_action: 项目经理核验本报告SHA后进入首批RC1用户测试门；任何真实联调、生产或发布另立Ticket审批。
```
