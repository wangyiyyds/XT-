# TKT-AI-101-QA BE-GEN / FE 独立审查门

- 时间：2026-08-01 16:53:04 +08:00（Asia/Shanghai）
- 范围：业务源码只读；仅记录本次两个源码契约审查门。
- 限制：本记录不批准共享API集成、真实认证联调、浏览器运行时三宽、端到端或构建门。

## A. BE-GEN matrix_compliance

- 决定：`APPROVE`
- 唯一缺陷：无。
- 冻结审查对象：
  - `backend/app/services/matrix_compliance.py` SHA256 `7EAEEAD5D8C10BA66DDF309E8ABB730DD6615FA20BE7C710BEF0B45B4105EF8A`
  - `backend/tests/test_matrix_compliance.py` SHA256 `2397CBB96F366D2CDFE8CCFC5C66EF35709330A19FFD1167108A40E1293977E4`
- 显式未知高风险：`risk_level=high|critical` 且无法匹配已知类型时统一转为 `unclassified`，在没有对应已核实证据时进入 `compliance_blocked`；两种等级均有反向参数测试。
- 真实引用字段：输出严格投影 `ACTUAL_CITATION_FIELDS` 的 generation、knowledge base/revision、document、chunk、source label、excerpt及matched/used计数；只保留完整且matched/used均大于0的片段，知识库选择、检索分数和未使用命中不冒充引用。
- 复杂度审查：纯函数、两个冻结dataclass和一个业务枚举均有实际语义；未发现单实现接口、工厂、包装层或新增依赖。Ponytail复杂度结论：`Lean already. Ship.`
- 执行：`python -m pytest -q tests\test_matrix_compliance.py` → `13 passed in 1.19s`；Ruff检查通过；2个文件格式检查通过。
- 后续门：共享API/持久化接线和完整生成链仍为 `BLOCKED_BY_GATE`。

## B. FE 规则/身份只读底座

- 决定：`APPROVE`
- 唯一缺陷：无。
- 冻结审查对象：
  - `frontend/src/stores/contentMarketing.ts` SHA256 `5B964E5AE7A165C51E4B13CF7344B1CF839A4AD853204513D50D052642A29CA6`
  - `frontend/src/views/content/MatrixDailyCreateView.vue` SHA256 `B8236BE5A913D35611E1F8B060E1F05D6A9E05BB40A3A42C63B201BD5AB7ED88`
  - `frontend/src/router/index.ts` SHA256 `5C9B2D0653DDC17BC9A027C54EFAD54FA1A1AFB6D8B4B8FE718006D4A4A36FC1`
  - `frontend/src/components/CapabilityNotice.vue` SHA256 `9284E33133E227F7A2F3F997992A7C923E1CDD6E83F45FCA0BC450A39A3AE821`
- 真实数据边界：store仅调用既有 `listContentPlaybooks` 与 `listMatrixIdentities`；页面只渲染接口返回的规则、不可变版本和身份版本，无mock/fixture或伪造任务结果。
- 任务门禁：类型与页面均明确保持 `BLOCKED_BY_GATE`；页面没有任务创建、查询或模拟请求。
- 错误与旧数据：401/403进入 `forbidden` 并清空旧数据，避免认证失效或换号后泄露前一代理内容；普通失败保留previous data，同时展示失败与重试提示。
- 路由：`/content/matrix-daily/create` 明确 `requiresAuth: true`。
- 三宽源码契约：全局border-box；页面width 100%、min-width 0、`minmax(0, 1fr)`并裁剪横向溢出；页面重试和CapabilityNotice操作热区至少44px。375/390/428真实运行仍未执行。
- 执行：`pnpm run typecheck` → 退出码0；八项只读静态契约检查为 `8 PASS / 0 FAIL`。
- 后续门：认证本地后端的成功/空/401/403真实联调、弱网旧数据恢复、375/390/428浏览器测量和构建均保持 `BLOCKED_BY_GATE`。

## C. BE-CORE 任务创建、幂等与归属快照

- 时间：2026-08-01 17:00:27 +08:00（Asia/Shanghai）
- 决定：`APPROVE`
- 唯一缺陷：无。
- 范围：只批准草稿任务创建、创建作用域幂等和服务端归属快照；不批准任务执行、检查点重试、共享生成、模型调用或真实发布。
- 同键同指纹：相同代理、`create_task`、Idempotency-Key与规范化请求指纹复放返回同一任务；任务、目标、知识快照、幂等记录、实际引用计数稳定为 `1/1/1/1/0`。
- 异指纹冲突：同作用域Key携带不同请求指纹稳定返回409 `CONTENT_IDEMPOTENCY_CONFLICT`，上述行数不变。
- A/B隔离：幂等唯一约束包含服务端认证代理ID；B不能读取A任务，同名Key可为B创建不同任务。
- 归属快照：路由只传认证代理ID；规则版本、身份版本及其平台账号、选题、知识库均按该代理校验。任务冻结规则版本ID，目标冻结身份版本ID，知识快照冻结ID、名称与revision；响应不返回可伪造的agent_id，citation保持空。
- 零落行反向：跨代理规则/身份/知识库/选题、停用规则/身份/平台账号/知识库、空知识库、陈旧revision、伪造归属、嵌套auto_publish及缺少幂等Key均在写任务前拒绝；任务、目标、知识快照、幂等记录与citation计数保持零。
- 原子性：数据库唯一约束为 `(agent_id, action, idempotency_key)`；事务在完成任务、目标和知识快照后才把幂等记录置为completed并提交。唯一冲突回滚后按原作用域解析现有记录，不跨代理返回资源。
- 执行：`python -m pytest -q tests\test_content_daily_tasks.py` → `2 passed, 55 warnings in 4.33s`；11个锁内文件Ruff检查通过且 `ruff format --check` 为 `11 files already formatted`；复用 `qa/run_baseline.ps1` → 25个唯一编号、后端 `81 passed, 126 warnings in 23.09s`、前端typecheck通过、总退出码0。
- 锁内文件SHA256：
  - `backend/app/models.py` `179737295A1A9B2C5BE2E1F74AE30BC4C0D7A4C2C601E596C41EEF9A6E2218A7`
  - `backend/app/schemas.py` `85CD7A8CEF6CD6C658E143B4248A269164632390B34E6F7AD43B0F40563C5912`
  - `backend/app/api/router.py` `9627F536E369B6186D9CCBC542368BD15E4271110C6E02ECA19068F01A581883`
  - `backend/app/api/routes/content_marketing.py` `93680E96D6096DDF527450B5D98CBA273C6792CE4C168B5B45B9980070917338`
  - `backend/app/services/content_marketing_contract.py` `EA499DE88B52EA575C8C6EACBEDD5A28F2D0F4EB9B00357C83778E002EFF8F85`
  - `backend/app/services/content_definitions.py` `F69B7B24E881FBD60D8F10A347D94A9CC8EEF5229C4A60290B136510940320F3`
  - `backend/app/services/content_daily_tasks.py` `775FBB831D05D677EA7925D8AB510953580504BA7F4AA0086FD2988A25700592`
  - `backend/tests/test_content_marketing_contract.py` `A2022423D4799ED5BC4AACA3295ED549D171F243AF5BA38F2EF1E9B6D6E78591`
  - `backend/tests/test_content_definitions_api.py` `9CAB037119AC1C872A7BDA70420732ED2702D4EF3E93EFE7EAAE608F31AD3FDA`
  - `backend/tests/test_content_marketing_models.py` `DD539617CC59BB5135BAA84822428C1D928F9516ECF0472B934F704F038BF386`
  - `backend/tests/test_content_daily_tasks.py` `AA65C5E9CA8ABCDF0387E136949B3827AED193E8E03B121C7392B61AF372F248`
- 后续门：任务排队/执行、失败或部分结果检查点、执行/重试幂等、生成服务、模型调用与真实发布继续 `BLOCKED_BY_GATE`。

## D. BE-CORE queue/retry 幂等与 checkpoint 恢复

- 时间：2026-08-01 17:35:28 +08:00（Asia/Shanghai）
- 决定：`APPROVE`
- 唯一缺陷：无。
- 范围：仅批准草稿任务排队，以及 `failed`/`partial` 任务按检查点重试；不批准工作器执行、内容包/引用生成、模型调用、真实发布或部署。
- 幂等：作用域固定为服务端认证代理、动作与 Idempotency-Key，请求指纹固定为 `task_id`。同键重放返回同一任务且不重复增加任务或 target 的 `retry_count`；同作用域同键异任务稳定返回 409 `CONTENT_IDEMPOTENCY_CONFLICT`。
- A/B 隔离：任务查询、幂等查询和幂等资源解析均绑定认证代理；B 访问 A 的任务返回 404，且不为 B 写入幂等记录。
- 状态与写入顺序：`queue` 只接受 `draft`，`retry` 只接受 `failed`/`partial`；缺少幂等键、非法状态、无合格 target 与未登录请求均在新增幂等记录前拒绝。唯一约束冲突回滚后仍按原代理/动作/键解析，不跨代理返回资源。
- checkpoint 恢复：状态改为 `queued` 时只把 checkpoint 的 `stage` 改为 `queued`，保留 `completed_steps`、`partial_results`、`current_step`、`error_step` 与 `error_summary`；仅 `failed`/`partial` target 重新入队并递增重试次数，`succeeded` target 保持成功且不递增。
- 零副作用：queue/retry 路径未检索知识、未创建内容包或引用、未调用模型/队列工作器、未发布；定向测试同时断言内容包与引用计数保持 0。
- 执行：`python -m pytest -q tests\test_content_daily_tasks.py` → `4 passed, 91 warnings in 6.01s`；Ruff 检查通过，3 个文件格式检查通过。为避免共享 SQLite 并发，本轮未重复运行后端全量。
- 冻结审查对象：
  - `backend/app/services/content_daily_tasks.py` SHA256 `2D1E210520759FCD55D5EB20D53B42AB1CF839FA7CA082F84C7B2B83527A8C39`
  - `backend/app/api/routes/content_marketing.py` SHA256 `9104B8002657F432A75C9C7D59BE042A3B81B81BD99C683F60C88219410B77F8`
  - `backend/tests/test_content_daily_tasks.py` SHA256 `3D1C675A715F1A4224EA6A3AAA97D723E5E2FBB4B53BD90B5D54F90FB9318534`
- 后续门：实际工作器、内容包/引用落库、模型调用、真实发布、端到端与构建继续 `BLOCKED_BY_GATE`。

## 安全声明

未修改backend/frontend/design/deploy，未调用付费模型，未连接生产数据库，未部署或真实发布。
