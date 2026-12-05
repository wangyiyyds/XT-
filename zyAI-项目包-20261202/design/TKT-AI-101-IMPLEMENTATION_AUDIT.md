# TKT-AI-101-UI｜测试版实际实现视觉差距审计

- 审计日期：2026-08-03（Asia/Shanghai）
- 审计结论：**REVISE**。现有测试版已证明创建页、任务 `partial` 页和三种内容包样例在 375/390/428px 下无横向溢出，现有可见按钮不小于 44px，页面无固定操作栏遮挡；但它尚未达到冻结 Gate04/Gate05 的信息表达和状态覆盖要求。
- 审计对象：只读检查当前 `frontend` 源码，以及 `frontend/evidence/TKT-AI-101-FE` 中现有截图、测量和复核记录。
- 冻结基准：`GATE4_VERSION_DIFF_ACCEPTANCE.md`、`GATE5_VIDEO_HANDOFF_ACCEPTANCE.md` 及对应已验收视觉稿。原型和原设计未修改。
- 边界：本文只记录视觉与交互差距，不改变接口、状态机或业务规则；“未见运行证据”不等同于断言功能必然失败。

## 一、已有证据可接受项

| 页面/状态 | 现有证据 | 当前判断 | 失败条件 |
|---|---|---|---|
| 创建页，正常长文案 | `create-375/390/428.png`、`runtime-measurements.json` | 三宽 `scrollWidth == clientWidth`，选择图标未被挤出，按钮 44px，无固定底栏遮挡 | 任一宽度出现横向裁切、选择控件被长标题推出或正文被底栏遮挡 |
| 任务详情，`partial` | `task-partial-375/390/428.png`、`runtime-measurements.json` | 三宽无内部溢出，失败原因完整换行，两个恢复操作均为 44px | 失败原因被截断、已有结果丢失、恢复动作小于 44px |
| 内容包读取，三个样例 | `package-detail-375.png`、`package-blocked-390.png`、`package-list-428.png`、`package-read-measurements.json` | 各样例无横向溢出、可见文字完整、按钮至少 44px | 任一样例出现横向裁切或操作热区不足 |
| 页面安全区基础 | `src/styles/base.css`、`src/components/ZyTopBar.vue`、现有测量中的 `fixed_content_bottom_count=0` | 顶部使用 `safe-area-inset-top`，详情页底部使用 `safe-area-inset-bottom`；当前任务页没有固定业务操作栏 | 真机刘海遮挡标题，或底部操作后续改为固定定位却未增加安全区和正文补偿 |

## 二、实际实现差距

以下每项均可在 5—10 分钟内独立判断通过或失败。

| ID | 页面 / 状态 | 实际证据与差距 | 通过标准 / 失败条件 | 优先级 |
|---|---|---|---|---|
| UI-GAP-01 | 任务详情 → 内容包版本关系；`ready/partial/weak` | 当前 `MatrixDailyTaskView.vue` 只渲染扁平 `package-list`，每行仅显示“原始包/父包 #ID”；没有只读原稿节点、父→子树、当前版本位置、改稿类型和不可覆盖说明。`package-list-428.png` 也只展示两条扁平记录。 | **通过：**按 `parent_package_id` 展示可追溯版本树，明确 original 只读、子版本和改稿类型，主操作不得表达为覆盖原稿。**失败：**只能靠列表顺序猜父子关系，或存在“保存/覆盖原稿”错觉。 | P0 |
| UI-GAP-02 | 版本差异；多账号 `ready/partial/weak/forbidden` | 当前源码没有 Gate04 的基准账号/对比账号选择器，也没有视角、开场钩子、语气、CTA、逐账号 citation 父→当前差异表。现有证据未覆盖 3 个以上账号任意两两比较、同账号自比阻止或 `partial` 可用账号过滤。 | **通过：**N 个真实账号可任意选择两个比较；同账号自比被阻止；`partial` 仅开放已返回账号；`weak` 保留选择并禁用；`forbidden` 零摘要；每个账号的 citation 变化独立归属。**失败：**账号数被固化、引用变化被合并或由正文推断。 | P0 |
| UI-GAP-03 | 内容包详情；`compliance_blocked/evidence_required` | `package-blocked-390.png` 中被阻止包仍以普通白卡、原始 JSON 和英文 `compliance_blocked` 展示；源码未把 `compliance_json` 转成高风险主张、证据不足原因、不可发布结论与恢复路径。与冻结稿的红色强阻止、风险条目及“补充可靠依据/改为非承诺表达”不一致。 | **通过：**首屏明确“不可用于发布/合规阻止”，逐条显示待核实主张、证据原因和恢复动作；阻止不能只靠颜色。**失败：**用户必须阅读 JSON/英文枚举才能知道被阻止，或仍可能误认为内容可用。 | P0 |
| UI-GAP-04 | 内容包详情；`ready_for_review/confirmed` 人工确认 | 当前只有单一“人工确认”按钮；确认前没有清楚说明确认对象、后果和“确认不等于发布/不等于已有分镜”，确认后仅显示原始 `confirmed` 状态和服务端时间。现有截图/测量没有覆盖确认前、loading、成功、403、409、弱网重试。 | **通过：**确认前说明边界并二次明确对象；loading 防重复；成功态中文可识别且保留确认时间；403 清空受保护内容；409 引导重读；弱网保留只读快照但阻止重复确认。**失败：**确认语义含糊、重复点击可见、冲突后仍显示旧可确认状态。 | P0 |
| UI-GAP-05 | 类型化改稿预检；`idle/loading/passed/403/409/weak/failure` | 源码已有四类改稿、指令、字符计数、只预检边界和错误提示；但没有任何该区域的实际截图/三宽测量。预检成功摘要仍直接显示服务端英文 `revision_type/proposed_status`，缺少对“将生成新子版本、不覆盖原稿”的父子视觉关系。 | **通过：**三宽实图覆盖长指令；所有选择/按钮≥44px；成功态用中文说明父包、改稿类型、拟议状态和“尚未创建子版本”；403 清除敏感输入，409重读，weak保留输入/上次结果且禁用冲突操作。**失败：**仅凭源码声明通过、英文枚举成为主要信息、或让用户误解为已生成/已覆盖。 | P1 |
| UI-GAP-06 | 视频交接；`requires_script_plan/verified_script_plan/loading/empty/failure/403/weak/ineligible` | 当前任务页无任何 Gate05 视频交接区或进入分镜/视频制作入口，也未消费真实 `script_id`。现有前端证据没有视频交接截图和路由反验。 | **通过：**默认 confirmed package 仅显示“进入分镜准备”，并说明 `package confirmed ≠ confirmed ScriptPlan`；只有服务端核验当前代理所属、状态 confirmed 的正整数 `script_id` 才显示“进入视频制作”；其余状态互斥且无计费/发布暗示。**失败：**入口缺失，或由 package/version 前端推断 script_id，或未核验即可进入视频制作。 | P0 |
| UI-GAP-07 | 内容包列表/详情；刷新 loading 与弱网 | `loadPackages()` 刷新时暂存旧列表，但失败后 `packageFailure()` 把 `data` 置空；`loadPackageDetail()` 开始即清空详情。测试版没有独立 `weak` 视觉态，因此网络波动时无法满足 Gate04/Gate05“保留最近一次只读快照并禁用状态动作”。 | **通过：**首次 loading 用骨架；有旧快照时弱网保留并明确“最近一次成功读取”，所有确认/改稿/版本/视频状态动作禁用，只允许安全重试。**失败：**弱网清空已读事实，或旧快照仍可执行状态变更。 | P1 |
| UI-GAP-08 | 内容包/任务 `403 forbidden` | 任务和包的 403 notice 已存在，确认接口 403 也会清空包状态；但现有运行证据未展示 403 画面，无法核对是否真正零摘要、无残留选中包、无旧 citation/改稿输入。 | **通过：**403 只显示权限说明和安全返回动作，package/account/content/citation/revision 输入均不渲染，尺寸为 0×0。**失败：**任何旧摘要、包 ID、账号名、引用或输入仍可见。 | P0 |
| UI-GAP-09 | `409 conflict`：确认与改稿预检 | 源码已分别映射“状态已变化”并提供重新读取；但无运行截图证明 notice 与旧按钮/旧结果互斥，也没有长服务端错误文案下的三宽证据。 | **通过：**409 后旧确认/预检结论不再作为当前事实，主恢复动作只有“重新读取”，长文案三宽不溢出且热区≥44px。**失败：**冲突提示与旧成功态并存，或用户可继续基于旧版本操作。 | P1 |
| UI-GAP-10 | `partial` 任务进度 | 现有三宽页能完整换行且保留检查点，但截图中的 `partial`、`generation`、内部失败步骤和英文错误摘要直接暴露；信息层级是普通卡片，未达到冻结进度稿“当前/失败步骤、已有结果、合法恢复”三层结论。 | **通过：**首屏先给中文“部分结果”结论；内部枚举作为次级技术信息或映射为用户文案；已完成结果、未完成步骤及唯一合法恢复清晰分组。**失败：**用户需解释英文枚举/内部步骤才能决定下一步。 | P1 |
| UI-GAP-11 | 长文案与结构化内容 | 现有测量证明不裁切，但任务正文、失败原因、账号快照和包正文以连续测试串或原始 JSON 展示；`overflow-wrap:anywhere` 只解决溢出，没有解决扫描、字段层级和语义可读性。 | **通过：**标题/摘要/正文/CTA/引用拆成语义区块；连续长串可换行且不挤压状态和动作；原始 JSON 仅作为可折叠技术详情。**失败：**原始 JSON 是主要内容，状态被长标题挤成逐字符换行，或阅读顺序不清。 | P1 |
| UI-GAP-12 | 状态标签与可访问性 | 任务和包状态直接显示 `partial/ready_for_review/compliance_blocked`；选中包只通过边框/底色区分，按钮未见 `aria-current/aria-pressed`。这虽不是纯颜色唯一状态，但读屏无法确认当前包。 | **通过：**状态使用中文主标签＋可选技术码；选中包提供程序化当前态；焦点可见；错误/阻止不只靠颜色。**失败：**读屏无法识别当前包，或用户必须理解后端枚举。 | P2 |
| UI-GAP-13 | 375/390/428、44px与安全区的新增功能证据 | 已有测量只覆盖创建页、`partial`、以及每个宽度各一个不同内容包样例；未覆盖版本树、双账号差异、确认、改稿预检、403/409/weak、合规长文案和视频入口。 | **通过：**上述每个新增验收单元至少有三宽测量；无横向溢出；所有可见交互≥44px；最后内容不被底部导航/安全区遮挡。**失败：**用“每个宽度不同状态各一张”代替同一关键状态三宽回归，或仅静态源码声明通过。 | P0 |

## 三、实施顺序建议

1. **先阻断错误决策：**UI-GAP-03、04、06、08，确保合规、确认、权限和视频前置门不会误导用户。
2. **再补核心认知：**UI-GAP-01、02，把版本树、多账号差异和逐账号真实引用变化补齐。
3. **再补恢复与表达：**UI-GAP-05、07、09、10、11、12。
4. **最后统一取证：**UI-GAP-13；同一关键状态在 375/390/428 三宽复验，不能沿用互不相同的三张样例替代。

## 四、Review 门结论

- 本审计文件已完成，可进入 `Review`。
- 原 Gate04/Gate05 设计仍冻结，未修改原型、前端、后端、QA、构建或生产环境。
- 测试版视觉实现本身 **尚不可判定通过**；P0 项关闭并补齐对应运行证据后，才可进行下一次 UI 实现验收。

## 五、UI-FE-REVISION-EXEC-001 最小复验（2026-08-03）

- 复验范围：仅核对冻结四文件 `contentMarketing.ts`、`contentMarketing.ts`（API）、`MatrixDailyTaskView.vue`、`test-package-revision-execute.mjs`，以及负责人提供的 375/390/428px 截图与 `revision-execute-measurements.json`；四文件 SHA256 分别为 `CA0EE4EF...11C6`、`CCBF8C3D...C923`、`5FF10A65...FA69E`、`A2B58DC6...FF3B`，与项目经理冻结值一致。
- 证据边界：三宽图片是“隔离 production CSS＋匹配执行态 DOM”，不是生产、真实账号或完整应用截图；它们只证明该匹配 DOM 在三宽下无横向溢出、无 fixed 遮挡，且“生成新版本”按钮高度为 44px。源码与专项测试证明 403 清场、409 重读入口、422 修正、未知结果同键重试和真实子版本成功路径，但不能替代真实接口/账号运行取证。
- 已核对的认知边界：页面把“仅执行预检”写为“不保存、不排队、不生成”，把执行动作命名为“生成新版本”，并明确“服务端创建真实子版本、不会覆盖原稿、不是发布”；该文案本身没有发布或覆盖原稿的危险暗示。

### 唯一结论：**REVISE**

| ID | 页面 / 状态 | 可复现证据 | 失败条件与影响 | 优先级 |
|---|---|---|---|---|
| UI-EXEC-REV-01 | 类型化改稿 → “生成新版本”提交中（`revisionExecution.status === "loading"`） | `MatrixDailyTaskView.vue:131` 规定 `canExecuteRevision` 只有在 `executingRevisionIntentKey === null` 时为真；点击后 `:468—469` 先写入请求键并进入 `loading`。但按钮在 `:793` 使用 `v-if="canExecuteRevision"`，因此提交中的同一时刻按钮被移出 DOM，`:797` 的 `loading` 绑定永远无法显示；模板也没有 `revisionExecution.status === 'loading'` 的状态提示。只读静态反验得到 `button_guard=true / can_execute_requires_key_null=true / pending_sets_key_before_loading=true / execution_loading_feedback=false`。负责人三宽 fixture 只渲染预检通过后的静态执行态，未覆盖提交中。 | **复现：**已确认父包完成预检后点击“生成新版本”，在 POST 未返回期间观察页面。**失败：**主动作和加载反馈同时消失，只剩被禁用的预检表单与边界文字；用户无法确认请求是否已提交，可能等待、返回或刷新，破坏“正在生成服务端新版本”的明确认知。**通过要求：**提交期间保留同一“生成新版本”动作位置，显示明确加载文案/进度并保持禁用防重复，同时提供可被辅助技术感知的状态提示；成功、未知结果和错误态再切换为各自恢复动作。 | P1 |

- 本轮只提交上述一条可复现缺陷，不扩第二批页面；未修改 frontend、backend、qa、deploy、其他 design、生产、模型、计费或发布内容。

## 六、UI-FE-REVISION-EXEC-R1 最小复验（2026-08-03）

- 复验范围：仅复验 `MatrixDailyTaskView.vue` 的提交中主按钮、独立状态提示及负责人三宽 loading 证据；页面 SHA256 为 `9EE092E97178FE98F3363C1C23FC5EC3CC74ABB7560155D5C862F1BB89BB7B8F`，负责人 `revision-loading-measurements.json` SHA256 为 `4C594CEB2FD0DED568AD4731BA53631EC3F9215B993D30CF1FC7EC715A5F757F`，均与冻结输入一致。
- 代码复验：`canExecuteRevision` 不再以请求键为空作为显示条件；提交时先写入请求键并进入 `loading` 后，按钮仍由 `v-if="canExecuteRevision"` 保留在 DOM。按钮以 `:loading="executingRevisionIntentKey !== null"` 显示“正在生成新版本”，并以同一条件禁用；提交函数另有请求键非空即返回的防重门。`loading/syncing` 期间还存在独立 `role="status" aria-live="polite"` 状态文字。
- 运行与三宽证据：专项测试新鲜复跑 `42 passed`。375/390/428px 三张 loading 截图已逐张目视检查，主按钮位置稳定、加载文案与独立“请勿重复提交”状态清晰，且“不覆盖原稿、不是发布”的边界仍可见。JSON 独立解析确认三宽按钮均 `visible=true`、`disabled=true`、`aria-disabled=true`、高度 44px；状态均 `visible=true`、`role=status`、`aria-live=polite`；`documentOverflow=false`、`offViewport=[]`、应用 authored fixed 为 0，三张截图文件 SHA 均与 JSON 记录一致。
- 证据边界：本轮图片仍是隔离 production CSS＋匹配 loading DOM，不是生产、真实账号或完整应用截图；因此结论只覆盖本门指定的 loading 状态、三宽重排和可感知反馈，不外推其他 13 项、真实接口或全应用可访问性。Impeccable 检测仅报告页面既有的两处侧边框提示（873/877 行），与本门 loading 修订无关，未扩为新缺陷。

### 唯一结论：**APPROVE**

R1 已关闭 `UI-EXEC-REV-01`：提交期间主按钮持续在 DOM，明确显示 loading 并禁用防重，独立状态可被辅助技术感知；375/390/428px 下满足 44px、无横向溢出、无正文越界或应用 fixed 遮挡。本轮未修改 frontend、backend、qa、依赖、其他 design、生产、模型、计费、部署或发布内容。

## 七、UI-FE-SCRIPT-HANDOFF Gate05 真实接线复验（2026-08-03）

- 冻结输入：types、API、任务页、专项测试 SHA256 分别为 `B3BC182984136D97DAA88F254E41134AE18057D0859E7E148A7E29FDD9B80442`、`69FF186B47208C80B781C8AD74044F0842FB40BEBDAFE303D789DD994241C488`、`84775519D53F59FDA59BD6315EDB11261801C629FA94A929573BF2B5A6476F50`、`B2F2AF1B228817E2BB272D472E9201C39EEB774CE8C29BFB36B9D5F8B251B860`；负责人三宽 JSON SHA256 为 `F65C5968A3A782613CA555D12D4841F303F6602AE2CDC328F62440738A95D40C`，均与项目经理冻结值一致。
- 已通过项：专项测试新鲜复跑 `87 passed`。提交中按钮保持在 DOM，显示“正在准备分镜”并禁用防重；独立状态使用 `role="status" aria-live="polite"`。边界文案明确只创建或复用 Script，不创建 VideoTask，也不调用模型、计费、入队、发布或部署。服务端返回 draft 时只进入编辑并显示“继续编辑分镜”，返回 confirmed 时才显示“进入视频制作”，且仍说明尚未创建 VideoTask。
- 三宽与证据边界：375/390/428px 截图已逐张目视检查；JSON 独立解析确认 loading 与同键重试热区均为 44px，三宽 `document.scrollWidth === clientWidth`、越界项为 0、应用 fixed 为 0，长边界文案完整换行。三张图是同页并列展示 loading 与弱网恢复的隔离 production CSS 证据夹具，不是互斥状态的真实运行截图，也不是生产、真实账号或完整应用；因此只用来证明原子控件视觉和三宽布局，状态互斥与恢复动作仍以冻结源码独立判断。

### 唯一结论：**REVISE**

| ID | 页面 / 状态 | 可复现证据 | 失败条件与影响 | 优先级 |
|---|---|---|---|---|
| UI-SCRIPT-HANDOFF-REV-01 | 内容包转分镜 → `not_found / conflict / invalid` 失败恢复 | `MatrixDailyTaskView.vue:133—146` 的 `canHandoffScript` 不读取 `scriptHandoff.status`；主按钮在 `:922—937` 只由 `canHandoffScript` 控制，并仅在请求键非空时禁用。服务端进入 `not_found/conflict/invalid` 后，`:539—544` 清除幂等意图并在 `finally` 清空 pending 键，却保留已确认包快照；因此主按钮重新启用并回落显示“进入分镜准备”。与此同时 `:949—952` 又分别要求“重新读取”或提示请求未执行。只读反验得到 `can_handoff_ignores_handoff_status=true / primary_button_guard_only_can_handoff=true / pending_key_cleared_in_finally=true / error_status_falls_back_to_prepare_label=true`。 | **复现：**在 confirmed 内容包点击“进入分镜准备”，让接口返回 404、409 或 422；响应结束后观察转分镜区。**失败：**页面同时保留一个可再次发起 POST 的主按钮和冲突/不可用恢复提示；404/409 用户可绕过“重新读取”直接基于失效快照再提交，422 则在没有修正入口时继续得到“进入分镜准备”。这使合法恢复动作不唯一且主次相互矛盾。**通过要求：**`not_found/conflict/invalid` 时不得保留可执行的“进入分镜准备”主按钮；404/409 只保留“重新读取”，422 提供明确可执行的修正/重读路径。`weak/failed` 才保留同一请求键重试；loading、draft、confirmed 行为不得回退。 | P1 |

- 本轮只提交上述一条可复现缺陷；未修改 frontend、backend、qa、原型、依赖、其他 design、生产、模型、计费、部署或发布内容。

## 八、UI-FE-SCRIPT-HANDOFF-R1 最小复验（2026-08-03）

- 复验范围：只复验已接受的 `UI-SCRIPT-HANDOFF-REV-01`。冻结页面 SHA256=`F016353DDD6F78754491C8C678B8F407DF0DBA8E2E66E404111F0651CAECDA26`，专项测试 SHA256=`3B336DE62F506BD1D4D13F0A10A6E910B3352551E8E1AE74560D0DA807DF1936`，负责人三宽错误态 JSON SHA256=`981CBE137AEC340117911A3F4561105A573D10A3488BFF27BD21BE2DC3EDF85C`，均与项目经理冻结值一致。
- 源码复验：`MatrixDailyTaskView.vue:133—147` 已使 `canHandoffScript` 显式排除 `not_found/conflict/invalid`，而主 POST 按钮仍只在 `canHandoffScript` 为真时渲染，因此三个确定性错误态均无旧“进入分镜准备”按钮。`:378—383` 的唯一恢复函数先重置旧 handoff 失败态，再读取当前选中包；`:958—960` 的 404/409/422 提示均只提供同一个“重新读取”动作。专项测试新鲜复跑 `88 passed`，并覆盖三态资格门为 false 及恢复前清旧状态。
- 三宽独立判断：已逐张目视检查 375/404、390/409、428/422 截图；三个错误卡分别明确说明“内容包不可用”“内容包状态已变化”“分镜准备未执行”，未残留主提交动作，恢复层级一致。JSON 独立解析确认每档 `mainPostButtonCount=0`、`totalButtonCount=1`，唯一“重新读取”按钮高度 44px；document/body/root 均无横向溢出，`outside=[]`、应用 `fixed=[]`，正文与动作无裁切或遮挡。
- 证据边界：三张图为隔离 production CSS 的确定性错误态夹具，不是生产、真实账号、后端或完整应用截图；结论只覆盖本次 404/409/422 恢复门。未重复 loading、weak/failed、draft/confirmed 或边界文案。Impeccable 检测仍仅报告页面既有两处侧边框提示（1102/1106 行），与本次恢复修订无关。

### 唯一结论：**APPROVE**

`UI-SCRIPT-HANDOFF-REV-01` 已关闭：`not_found/conflict/invalid` 时主 POST 按钮不渲染，404/409/422 各自只保留一个 44px“重新读取”恢复动作；375/390/428px 错误态无横向溢出、正文越界或应用 fixed 遮挡。本轮未修改 frontend、backend、qa、原型、依赖、其他 design、生产、模型、计费、部署或发布内容。
