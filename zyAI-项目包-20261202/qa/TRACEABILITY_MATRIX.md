# TKT-AI-101 需求—接口—测试追踪矩阵

状态快照：2026-08-02，TKT-AI-101-QA 恢复后三门独立复核。  
原则：`BLOCKED_BY_GATE` 表示接口、实现、设计或可执行环境尚未到门，不表示失败；`PASS_GATE` 只批准该行指定最小门，不自动批准共享接线；`REVISE_PENDING` 表示等待新冻结 SHA 复验。

| 测试编号 | 验收问题 | 需求/契约 | 预期接口或证据 | 执行入口 | 当前状态 | 放行条件 |
|---|---|---|---|---|---|---|
| QA-ISO-001 | 代理A不能读取代理B的规则、身份、任务、内容包、版本、轮换和引用 | 代理A/B隔离；归属来自Token | 定义API、任务API及资源查询的A/B越权用例 | `backend/tests/test_content_definitions_api.py`、`backend/tests/test_content_daily_tasks.py` + 后续QA集成入口 | BLOCKED_BY_GATE | BE-CORE与BE-GEN门由项目经理批准，补齐全部资源A/B查询 |
| QA-KB-001 | 任务冻结知识库ID+revision，但不伪造实际引用 | revision与真实引用分离 | 任务快照字段、citation命中/使用事实 | `backend/tests/test_content_daily_tasks.py`、`backend/tests/test_matrix_compliance.py` + 后续QA集成入口 | BLOCKED_BY_GATE | BE-CORE任务门与BE-GEN引用门通过并完成共享接线 |
| QA-VER-001 | 规则、账号、模型参数、知识库版本全程可追溯且历史不可变 | 版本不可变 | 版本资源及任务/内容包/改稿引用 | `backend/tests/test_content_definitions_api.py` + 后续QA集成入口 | BLOCKED_BY_GATE | 内容包与改稿持久化门通过 |
| QA-STM-001 | 合法状态跳转成功，非法跳转被服务端拒绝 | 草稿/排队/执行中/成功/失败/取消及部分结果 | 状态机契约与任务动作API | `backend/tests/test_content_marketing_contract.py` + 后续QA集成入口 | BLOCKED_BY_GATE | BE-CORE任务动作API到位 |
| QA-IDEM-001 | 创建、执行、改稿、重试的重复/超时/Worker重投不产生重复副作用 | 多作用域幂等 | 幂等键、请求指纹、资源计数与计费替身 | `backend/tests/test_content_daily_tasks.py` + 后续 `qa` 集成入口 | BLOCKED_BY_GATE | BE-CORE与BE-GEN全部幂等门通过；当前只观察到创建作用域 |
| QA-RETRY-001 | 失败重试从检查点恢复并保留步骤、摘要、次数和最终状态 | 失败恢复、部分结果不冒充成功 | 执行步骤/检查点/重试API | 后续 `qa` 集成入口 | BLOCKED_BY_GATE | 执行器与检查点门通过 |
| QA-CORE-CLAIM-001 | Worker claim单次领取、代次与失败检查点安全落盘 | BE-CORE claim门 | 条件领取、attempt隔离、failed/partial检查点 | `backend/tests/test_content_daily_tasks.py` + `qa/REVIEW_GATES_20260801.md` | PASS_GATE | claim门已通过；共享成功结果原子落盘仍未完成 |
| QA-CORE-SUCCESS-001 | 成功结果、内容包、引用和任务终态在同一原子边界落盘 | BE-CORE共享成功门 | 假执行器成功编排、事务回滚、迟到attempt拒绝 | `backend/tests/test_content_daily_tasks.py`、`qa/REVIEW_BE_CORE_SUCCESS_20260801.md` | PASS_GATE | 独立专项15项通过；service `B92D7FADE4277C761F97A1E04635FDEF5DA03AC748B0E65C8EE3324EC4371BCD`，test `7C5C062E9EC5048325C11D750426D747B3C1F1EBF24E398DED6986E911221219`；不放行Worker/模型/发布 |
| QA-PACKAGE-READ-001 | 认证用户只读分页内容包与单包详情，task引用事实保持not_loaded/null且包级citation不串包 | PACKAGE-READ四文件门 | A/B/跨task/package、稳定分页、跨页父链、损坏父链、身份快照白名单、零写入 | `backend/tests/test_content_daily_tasks.py`、`qa/REVIEW_RESUME_GATES_R2_20260802.md` | PASS_GATE | CPython 3.12.10环境独立复跑4 passed/15 deselected，Ruff与格式通过；四文件SHA与先前冻结值一致 |
| QA-COMP-001 | 无真实证据的高风险薪资、就业率、承诺、岗位、案例、名额主张被阻止 | 合规反向测试 | 合规纯服务与可发布状态门 | `backend/tests/test_matrix_compliance.py`、`qa/test_begen_r3_gate.py` | PASS_GATE | generation R3已通过；service `EAF06A6728DAC0E4C3C228D5A819D057E1727D1E02A334877B27FD29855B4CFD`，test `2629B32A4E7472883970417D3AC5FAD1B4E408403B40D0B70030A02892D6EC39`；共享成功落盘/API接线仍未完成 |
| QA-ROT-001 | 同主题多账号有可测差异；同日撞题和近期重复被拦截或转人工确认 | 轮换防重复 | 指纹、相似度、冲突决策 | `backend/tests/test_matrix_rotation.py`、`qa/test_begen_rotation_gate.py` | PASS_GATE | rotation R2已通过；service `E3E5936DAF49EB0DE9E90E1906DCE1C47F09AFF5B6CF3432686994B0ECDDA3B6`，test `8AE8C3DB1E74CE9759FDD5A4B846C94E30378777E446ECC471893683D74DF509`；认证调用方A/B过滤仍未完成 |
| QA-GEN-ROT-OUTPUT-001 | 生成服务只输出服务端可信轮换决策链与可直接映射的持久化事实，旧入口不得冒充可信结果 | BE-GEN可信轮换输出 | 严格字段、A/B、候选顺序、无候选、正文伪造、citation generation绑定、rotation=None与模型字段映射 | `backend/tests/test_matrix_generation.py`、`qa/test_be_gen_trusted_rotation.py`、`qa/REVIEW_BE_GEN_TRUSTED_ROTATION_20260803.md` | PASS_GATE | owner 21项、生成/轮换/合规44项、QA 9项、Ruff/格式均通过；仅批准纯输出，共享同事务消费仍由BE-CORE下一门验收 |
| QA-CORE-ROT-PERSIST-001 | 每个新package在共享成功事务内恰好原样持久化一条可信轮换记录，所有错配、重复与约束异常零残留 | BE-CORE可信轮换同事务持久化 | rotation=None、A/B/task/identity/date错配、非attempt、人工复核、重复完成、数据库约束及逐字段映射 | `backend/tests/test_content_daily_tasks.py`、`backend/tests/test_matrix_generation.py`、`qa/test_be_gen_trusted_rotation.py`、`qa/REVIEW_BE_CORE_ROTATION_PERSISTENCE_20260803.md` | PASS_GATE | 定向5项、共享全文件26项、BE-GEN/QA相关30项、联合56项及Ruff/格式均通过；仅放行共享事务门，不放行真实Worker/模型/部署/发布 |
| QA-REV-001 | 精简压缩生成子版本且不覆盖原稿 | 四类改稿 | revision API/父子版本/引用与合规报告 | 后续BE-GEN专项测试 + `qa` 集成入口 | BLOCKED_BY_GATE | 改稿服务与持久化门通过 |
| QA-REV-002 | 三秒钩子生成子版本且不覆盖原稿 | 四类改稿 | 同上 | 后续BE-GEN专项测试 + `qa` 集成入口 | BLOCKED_BY_GATE | 同上 |
| QA-REV-003 | 受众共鸣生成子版本且不覆盖原稿 | 四类改稿 | 同上 | 后续BE-GEN专项测试 + `qa` 集成入口 | BLOCKED_BY_GATE | 同上 |
| QA-REV-004 | 翻新降重生成子版本，且不能绕过事实与合规门 | 四类改稿及合规反向 | 同上及高风险主张复检 | 后续BE-GEN专项测试 + `qa` 集成入口 | BLOCKED_BY_GATE | 同上 |
| QA-REV-NEXT-001 | revisions纯服务生成不可覆盖子版本并保留父链、引用和合规事实 | 下一轮BE-GEN revisions门 | 四类改稿纯服务及反向测试 | 下一轮最小复验入口，见`qa/NEXT_MINIMAL_REVIEW_20260801.md` | READY_BASELINE | revisions R2已冻结，可独立静态/专项复验；service `91148580E03376C5B3BB206629A838047B5AB6F846F9083A950A26A1B3F909FA`，test `4F432B7F05F9C275D84498B10B5FA27877B91CC310808254F5EAC0B92E975184`；尚未把本计划项写PASS |
| QA-REV-PREFLIGHT-001 | confirmed父包的四类改稿请求只做归属与契约预检，不持久化、不排队、不生成 | BE-CORE Gate 3 revision-preflight | 未登录、A/B、跨task/package、父链、状态、confirmed_at、类型、额外字段、重复与全表零新增 | `backend/tests/test_content_daily_tasks.py`、`qa/REVIEW_BE_CORE_REVISION_PREFLIGHT_20260803.md` | PASS_GATE | 独立专项4 passed、PACKAGE-READ/父链相关合并8 passed；响应固定false/false/false/null，四文件Ruff与格式通过；不放行真正改稿、child持久化、队列或生成 |
| QA-FE-REV-PREFLIGHT-001 | 前端只展示零副作用预检事实，错误和弱网状态不泄露旧授权摘要且移动端可安全操作 | FE revision-preflight R2 | 严格响应、额外/回显错配、403/404/409/422、重复、弱网、禁用成功文案、三宽与44px | `frontend/scripts/test-revision-preflight.mjs`、`qa/test_fe_revision_preflight_state.mjs`、`qa/fe_revision_preflight_measurements.json`、`qa/REVIEW_FE_REVISION_PREFLIGHT_R2_20260803.md` | PASS_GATE | 26+19+32及QA 6项通过；typecheck、998-module隔离构建和五份冻结SHA通过；375/390/428均scroll==client、溢出/底栏0、最小交互44px |
| QA-PACKAGE-CONFIRM-001 | 当前代理只能把一致的review-ready包确认一次，并保持全部生成、引用、轮换、claim和任务事实不变 | BE-CORE人工确认API | 严格空体、认证/归属、succeeded/partial、并发/重放、服务端时间、状态/时间/任务/target/合规/父链fail-closed | `backend/tests/test_content_daily_tasks.py`、`qa/test_be_core_package_confirm_gate.py`、`qa/REVIEW_BE_CORE_PACKAGE_CONFIRM_20260803.md` | PASS_GATE | 定向5项、content_daily_tasks+contract 62项、独立QA 2项、Ruff/格式及四份冻结SHA通过；仅放行人工确认，不放行改稿生成/模型/计费/部署/发布 |
| QA-FE-PACKAGE-CONFIRM-001 | 前端只以严格空请求确认合格包，并仅接受完整服务端confirmed事实更新和解锁预检 | FE人工确认最小接线 | 开放条件、无乐观更新、单pending、A/B/task/package迟到、契约错配、401/403/404/409/422/500/弱网、重读与三宽44px | `frontend/scripts/test-package-confirm.mjs`、`qa/test_fe_package_confirm_gate.mjs`、`qa/fe_package_confirm_measurements.json`、`qa/REVIEW_FE_PACKAGE_CONFIRM_20260803.md` | PASS_GATE | 负责人30+26+19+32项、QA 31项、严格typecheck、998-module隔离构建通过；项目经理补充375/390/428只读测量全绿；仅放行FE确认接线 |
| QA-NEXT-VIDEO-API-001 | confirmed内容包的视频交接只读API只返回可信意图且全表零副作用 | 下一测试版视频交接API | 未登录、A/B、跨task/package、状态/时间/target/身份/父链/citation/合规错配、重复读取与零Script/VideoTask/模型/计费/发布 | `qa/test_be_core_video_handoff_api_gate.py`、`qa/REVIEW_BE_CORE_VIDEO_HANDOFF_API_20260803.md` | PASS_GATE | 冻结四文件精确匹配；独立3、专项4、相关101通过，Ruff/格式通过；APPROVE仅限只读API |
| QA-NEXT-REV-RESULT-001 | 四类可信改稿只输出不可变子结果并继承真实引用、轮换与合规事实 | 下一测试版BE-GEN改稿结果 | 四类型/非法类型、A/B、父链及全部归属错配、正文伪造、citation绑定、refresh合规反向与零持久化/模型副作用 | `qa/test_be_gen_revision_result_gate.py`、`qa/REVIEW_BE_GEN_REVISION_RESULT_20260803.md` | PASS_GATE | 冻结两文件精确匹配；独立15、负责人/相关71通过，Ruff/格式通过；expected_parent_version仅为CAS事实 |
| QA-NEXT-FE-VERSION-TREE-001 | 前端仅按现有包列表构建账号隔离版本树并对损坏父链/迟到/弱网fail-closed | 下一测试版FE版本树 | A/B、跨task/target/identity、循环/孤儿/重复版本、迟到响应、弱网保留、task引用边界及375/390/428无溢出/44px | `qa/test_fe_package_version_tree_gate.mjs`、`qa/fe_package_version_tree_measurements.json`、`qa/REVIEW_FE_PACKAGE_VERSION_TREE_20260803.md` | PASS_GATE | 冻结三文件及package/lock精确匹配；独立、15+19+30+26+32、typecheck/build与三宽通过 |
| QA-NEXT-REV-PERSIST-001 | 可信改稿子包及citation/rotation/compliance/claim在共享事务恰好落盘一次 | 下一测试版共享改稿持久化 | confirmed父包、A/B及全归属、类型/父链、原样事实、重复/并发幂等、约束回滚零残留与零模型/计费/发布 | `qa/test_be_core_revision_persistence_gate.py`、`qa/REVIEW_BE_CORE_REVISION_PERSISTENCE.md` | PASS_GATE | 六份冻结事实匹配；独立5、负责人8、相关合并116、隔离全量225、Ruff/格式通过；默认测试库未写，QA副本保留；仅批准事务门 |
| QA-NEXT-E2E-001 | 本地替身完成任务到确认、改稿、视频交接闭环且生产能力不可达 | 最终E2E | A/B全链隔离、幂等/未知网络、合规防绕过、真实citation/轮换/版本一致、加载/空/失败/partial/三宽及生产/模型/发布反向 | `qa/test_matrix_daily_e2e.py`、`qa/evidence/TKT-AI-101-E2E/manifest.json`、`qa/REVIEW_MATRIX_DAILY_E2E.md` | PASS_GATE | 六SHA匹配；E2E 3、冻结端点/事务16、相关22、FE版本树/确认31/预检6及Ruff/格式通过；新QA SQLite保留，默认test.db禁用；仅批准本地闭环 |
| QA-VID-001 | 已确认口播无损进入现有分镜/视频链路并保留版本、引用、归属 | 转视频衔接 | 交接服务与现有video task接口 | `qa/test_video_handoff_gate_stdlib.py`、`qa/REVIEW_RESUME_GATES_R2_20260802.md` | PASS_GATE | 自环反例修订后owner 35 passed、QA 12 checks passed、Ruff/format通过；仅放行requires_script_plan纯意图，不放行共享API、Script/VideoTask、模型、计费或发布 |
| QA-UI-375 | 375px无横向溢出，长文、引用面板和底部操作不遮挡 | 移动响应式 | 浏览器截图、scrollWidth、关键状态 | `qa/test_fe_runtime_evidence.py`、`qa/REVIEW_FE_RUNTIME_R4_20260802.md` | PASS_GATE | R4新图与JSON独立复核：create/partial长连续文字完整，scroll==client，内部溢出0，底栏0，恢复热区44px |
| QA-UI-390 | 390px无横向溢出且状态可恢复 | 移动响应式 | 同上 | `qa/test_fe_runtime_evidence.py`、`qa/REVIEW_FE_RUNTIME_R4_20260802.md` | PASS_GATE | R4同批新证据复核通过；create/partial均无可见裁切或横向溢出 |
| QA-UI-428 | 428px无横向溢出且状态可恢复 | 移动响应式 | 同上 | `qa/test_fe_runtime_evidence.py`、`qa/REVIEW_FE_RUNTIME_R4_20260802.md` | PASS_GATE | R4新图右缘完整，长任务正文与失败原因正常换行；其余指标同批通过 |
| QA-UI-STATE-001 | 创建、处理中、成功、失败、部分结果、无知识命中、合规阻止、重试、空、越权、弱网均清晰可恢复 | 前端状态矩阵 | 三档截图、交互及断网/恢复记录 | 后续 `qa` 浏览器入口 | BLOCKED_BY_GATE | UI状态矩阵与FE实现通过 |
| QA-FE-CIT-001 | 未生成内容包时不得把占位0显示为真实引用0条 | FE引用事实 | create/task页面事实文案与服务端生成状态 | `qa/test_fe_task_gate_static.py` + 新SHA复验 | PASS_GATE | FE TASK R2该项已通过：生成前显示尚未产生，服务端返回真实内容包/citation事实后才显示数量 |
| QA-FE-PACKAGE-READ-001 | FE只在单包详情展示真实citation，task保持not_loaded/null；列表平铺版本且A/B、跨task与损坏父链fail-closed | PACKAGE-READ前端接线 | 两个认证只读接口、运行证据JSON与375/390/428截图 | `qa/test_fe_package_read_gate.py`、`qa/test_fe_package_read_identity_mismatch.mjs`、`qa/REVIEW_FE_PACKAGE_READ_R2_20260803.md` | PASS_GATE | 唯一身份版本错配修订已关闭：QA列表/详情2反例、负责人19项、既有32项、主入口2项、typecheck及998-module build全部通过；锁哈希不变 |
| QA-FE-IDEM-001 | 未知网络结果跨路由/重载复用同一代理、动作和指纹的幂等意图 | FE耐久幂等 | create/queue/retry持久意图、切号与迟到响应反向 | `qa/test_fe_task_gate_static.py`、`qa/test_fe_task_r3_storage_atomicity.mjs`、`qa/REVIEW_FE_TASK_GATE_R4_20260801.md` | PASS_GATE | FE TASK R4独立APPROVE：单次完整setItem，写失败0遗留`{}`且0网络；负责人32项通过。util `8F294088FAF195B036BFED666644644BA00E0361170B140C4983F7FE1A81F2C9`，test `5113CBCCAA450262B5E43C1F0D0CCA8CF47B2EA17F7D5C7F29BC88D24BE69396` |
| QA-UI-VERSIONS-001 | N账号可切换并逐账号核对citation，版本父链与不可覆盖语义保持 | UI Gate04版本差异 | N账号选择、逐账号citation、partial/forbidden/weak、三宽44px | `qa/test_ui_gate4_static.py` + 真实FE后续复验 | PASS_GATE | UI Gate04 R2项目经理APPROVE：N账号选择/逐账号citation设计通过；仅设计门通过，真实FE仍BLOCKED_BY_GATE |
| QA-UI-VIDEO-001 | 未核验ScriptPlan时不得进入视频制作；仅已核验confirmed script_id可进入既有视频路由 | UI Gate05转视频设计 | requires_script_plan与verified_script_plan动作/路由边界 | `qa/TRACEABILITY_UPDATE_03_20260801.md` + Gate05新冻结材料复验 | REVISE_PENDING | Gate05 Review→REVISE：requires_script_plan只能“进入分镜准备”且0视频路由；verified_script_plan才允许“进入视频制作” |
| QA-REG-AUTH-001 | 注册登录既有链路不回归 | 既有链路回归 | auth单元/接口测试 | `backend/tests/test_auth.py` + 前端后续E2E | READY_BASELINE | 完整E2E环境到位 |
| QA-REG-KB-001 | 私有知识库及代理隔离既有链路不回归 | 既有链路回归 | knowledge base单元/接口测试 | `backend/tests/test_knowledge_bases.py` + 前端后续E2E | READY_BASELINE | 完整E2E环境到位 |
| QA-REG-TOPIC-001 | 选题链路不回归 | 既有链路回归 | topics单元/接口测试 | `backend/tests/test_topics.py` + 前端后续E2E | READY_BASELINE | 完整E2E环境到位 |
| QA-REG-SCRIPT-001 | 原文案链路不回归 | 既有链路回归 | 全量pytest及前端typecheck | `qa/run_baseline.ps1` | PASS_BASELINE | 后续补E2E |
| QA-REG-VIDEO-001 | 分镜、视频生成及任务查询既有链路不回归 | 既有链路回归 | ai_video单元/接口测试 | `backend/tests/test_ai_video.py` + 前端后续E2E | READY_BASELINE | 完整E2E环境到位 |
| QA-REG-PUBLISH-001 | 社交账号/发布既有链路不回归，首批功能不改变真实发布状态 | 禁止真实发布 | integrations测试及只读契约检查 | `backend/tests/test_integrations.py` + 后续QA集成入口 | READY_BASELINE | 仅允许本地替身/测试环境 |
| QA-BASE-BE-001 | 后端现有全量pytest保持通过 | 构建前基线 | pytest汇总及退出码 | `qa/run_baseline.ps1` | PASS_BASELINE | 可执行入口复跑77 passed |
| QA-BASE-FE-001 | 前端现有typecheck保持通过 | 构建前基线 | vue-tsc输出及退出码 | `qa/run_baseline.ps1` | PASS_BASELINE | 本轮退出码0 |

## 覆盖核对

- 正常、空、失败、重复、越权、弱网、部分结果已分别落入上述唯一编号；尚无实现或页面的项目统一为 `BLOCKED_BY_GATE`。
- 构建不在首单元执行；只有所有开发门和 UI 门通过后才申请构建验收。
- 任何真实付费模型、生产连接、真实平台授权/发布均没有执行入口。
- 2026-08-01 恢复复跑：矩阵校验为25个唯一编号；首次后端全量为79 passed，并行BE-GEN写入后最终复验为81 passed；前端typecheck两次均通过。BE-CORE、BE-GEN、FE、UI目录锁仍为Active，因此新出现的开发测试只作为只读门内观察，不把对应首批能力改报为通过。
- 当前证据见 `BASELINE_20260801.md`；2026-07-30 首轮证据保留为历史对照，不覆盖。
- 2026-08-01增量收口：BE-CORE claim、BE-GEN R3与rotation R2分别记为`PASS_GATE`，但共享成功原子落盘和认证调用方A/B历史过滤保持`BLOCKED_BY_GATE`；FE两项与UI Gate04 N账号/citation项为`REVISE_PENDING`，等待新SHA。
- 下一轮四个最小复验入口见`NEXT_MINIMAL_REVIEW_20260801.md`；其中已完成项以矩阵最新状态为准。
- 2026-08-02恢复复核：BE-CORE四文件SHA与冻结现场一致，但仅有Python 3.13且`.venv`解释器缺失，本轮功能复跑结论为`REVISE（验收环境）`；VIDEO-HANDOFF标准库动态反例10项通过；FE原子写冻结源码门7项通过，但Node动态入口因TypeScript依赖缺失未执行。详见`REVIEW_RESUME_GATES_20260802.md`。
- 2026-08-02 R2：恢复CPython 3.12.10与前端锁定依赖后，PACKAGE-READ 4项通过；VIDEO-HANDOFF自环反例经最小修订后owner 35项与QA 12项通过；FE幂等32项、QA静态6+7项、typecheck和997-module build通过，但仍缺当前真实页面三宽运行证据，保留唯一`REVISE`。详见`REVIEW_RESUME_GATES_R2_20260802.md`。
- 2026-08-02 R4：仅按新六图、新JSON及两源码SHA重新复核，不沿用R3裁切结论。375/390/428的create与partial页面均为真实本地链路页面，长文字完整、scroll==client、内部溢出0、底栏0、恢复热区44px；幂等32项、QA静态6+7项、typecheck及997-module build独立通过。该`PASS_GATE`只覆盖本批create/partial响应式门，不放行PACKAGE-READ接线、生产、发布或付费能力。
