# TKT-AI-101-QA / QA-NEXT-E2E-001 最终本地E2E

- 状态：`Review`
- 唯一结论：`APPROVE`
- 时间：2026-08-03（Asia/Shanghai）
- 写入边界：仅 `qa`；backend、frontend、design、deploy 全程只读。

## 结论

在全新 QA 后端副本和其独立 SQLite 中，A/B 代理已完成本地事实闭环：

`任务创建/重放 → 排队/重放 → 本地服务夹具记录可信原包 → 包列表/详情 → 人工确认 → 零副作用预检 → 认证POST /revisions → rewrite子包读取/确认 → 视频交接意图`

该闭环验证了身份、规则、知识库 revision、真实 citation、版本父链、合规与轮换事实一致性；未触发真实账号、外部模型、付费、计费、部署、上传或发布。

本 APPROVE 只批准当前测试版最终本地 E2E，不批准生产、真实平台或发布。

## 六份冻结SHA与运行时路由

| 文件 | SHA256 | 结果 |
|---|---|---|
| `backend/app/schemas.py` | `554148270B77907C811066EB8711661B6781B126DAD298CE0425C1E2C1C0EAE5` | MATCH |
| `backend/app/services/content_daily_tasks.py` | `0079843C8DC1D3697C9D7E53659A409DEBAC99B8B551EA1A2FAF76D77AF27055` | MATCH |
| `backend/app/api/routes/content_marketing.py` | `676823D32E2B6861C94A7B0387001BAE23762CBC620871619A28BA0010C5B402` | MATCH |
| `backend/tests/test_content_daily_tasks.py` | `7B25337BCC46EFC9EECD2FC9F320554F74C0B06DA8FC78041F8106A0CB1E7014` | MATCH |
| `backend/app/services/matrix_revision_execution.py` | `06509A9225CCCF57AFC937FBAF079A714C94DFAF6F0A207C725387F5535830E9` | MATCH |
| `backend/tests/test_matrix_revision_execution.py` | `1C36855C25450FDAEEF571585778C724F73AC4849EC76BD0158BEF91DAFF2E9C` | MATCH |

FastAPI 运行时存在：

`POST /api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/revisions`

端点名为 `post_daily_content_revision`，调用本地 mock 编排并进入已批准共享事务服务。非 mock provider 在数据库访问和任何 provider 调用前返回 409。

## 独立闭环覆盖

| 要求 | 实际证据 | 结果 |
|---|---|---|
| A/B隔离 | B读取A任务/父包、执行改稿、读取子包视频交接均404；拒绝前后全表快照一致 | PASS |
| 身份/规则/知识revision | 创建响应冻结A的 playbook、identity与知识库revision；父子包身份一致，真实citation保留相同知识revision | PASS |
| 严格请求/伪造事实 | 缺认证401；额外`content_json`等客户端事实422且零写入；负责人反例还覆盖递归嵌套伪造 | PASS |
| 创建/排队幂等 | 同键同指纹返回同一任务/排队响应；同键异指纹409 | PASS |
| 确认幂等 | 父包重复确认返回同一完整详情和同一服务端确认事实 | PASS |
| 改稿未知结果 | 首次响应视为可能丢失后，用同键同请求重试返回同一完整子包，全表无变化 | PASS |
| 同键异指纹 | 同键变更instruction返回`CONTENT_IDEMPOTENCY_CONFLICT`，全表无变化 | PASS |
| CAS/并发/约束 | 冻结专项覆盖错误父版本、同键并发、不同键CAS竞争和唯一约束失败，输家零残留 | PASS |
| 合规不可绕 | 高风险客户端instruction不进入正文；子包正文保持服务器父事实，client-owned正文/合规/citation字段被422拒绝 | PASS |
| 真实citation | 父详情仅返回真实命中citation；子citation由服务器生成ID重新绑定，知识库、revision、文档、chunk和使用计数保持可信 | PASS |
| 版本父链 | 列表最终恰好为父v1与子v2，子`parent_package_id`精确指向父包 | PASS |
| live provider零外调 | QA安装禁止provider调用断言；负责人专项对`qwen/disabled`均409且数据库零变化 | PASS |
| 视频交接 | 确认后的子包返回同一标题/正文与`requires_script_plan=true`；重复GET零写入，Script/VideoTask行数为0 | PASS |

## 命令与结果

| 入口 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| `pytest -q qa/test_matrix_daily_e2e.py` | 完整HTTP闭环、冻结/三宽校验全绿 | `3 passed, 39 warnings in 5.53s` | 0 |
| 副本内`revision_result + revision_execute_http + matrix_revision_execution` | 新端点与冻结事务反向全绿 | `16 passed, 35 deselected in 16.50s` | 0 |
| 副本内创建/排队/重试/包读/确认/预检/交接相关集 | 相关既有链路无回归 | `22 passed, 27 deselected in 21.47s` | 0 |
| `node qa/test_fe_package_version_tree_gate.mjs` | 版本树/迟到/弱网/状态通过 | `QA package-version-tree independent checks passed` | 0 |
| `node qa/test_fe_package_confirm_gate.mjs` | 确认状态反例通过 | `31 passed` | 0 |
| `node qa/test_fe_revision_preflight_state.mjs` | 预检状态反例通过 | `6 passed` | 0 |
| Ruff及格式：六冻结文件+最终E2E入口 | 无lint/格式漂移 | `All checks passed`；`7 files already formatted` | 0 |

## 三宽与前端状态

最终 E2E 入口重新读取并校验以下当前证据：

- 版本树测量 SHA：`9DF2A51E13FFA2E38936B0721EDB56CDB8DDD9934487CD73A684550B8A59966B`
- 人工确认测量 SHA：`E845C4B887FB084D4C89A2F6796694069716336970A3014BCA1880947200FA53`
- 改稿预检测量 SHA：`3749DC7257E5CAB3FC9FABBED735857E651366F8368164F21A76DDFEE7F299AD`

375/390/428 均满足 document/body/main/section 的 scrollWidth==clientWidth，业务越界与 fixed 元素为0，正文/确认区/版本行在视口内，确认、预检、重试、刷新和账号选择热区均不低于44px。Node状态入口覆盖loading、empty、failure、partial、confirmed、version tree与弱网恢复。

本轮没有重新打开浏览器截图；复用的是已分别独立验收并冻结的当前JSON/截图，其中人工确认测量明确归属项目经理补充执行，不冒充QA浏览器执行。

历史 `qa/test_fe_runtime_evidence.py` 在收集时按预期发现旧R4 View SHA `D7C0...` 与当前已批准 `34FBD...` 不同。该入口在`BASELINE_TEST_RELEASE_20260803.md`已登记为历史漂移，不能替代上述当前三份证据，亦不构成产品回归。

## 数据库隔离

- 新副本：`qa/runtime-matrix-daily-e2e-20260803-r2`，189文件、3,542,882字节。
- 隔离库：`qa/runtime-matrix-daily-e2e-20260803-r2/backend/.local/test.db`，729,088字节，SHA256 `CD5FB0C8F74E988C06EC79620656AC2F5954978718BAB85C4AF16E01928D4C8C`。
- 副本创建时明确只复制`app/tests/alembic/pyproject.toml/alembic.ini/uv.lock`，未复制任何`.local`；测试后保留副本和数据库，不删除。
- 本轮未读取、写入、复制、恢复或删除`backend/.local/test.db`，也未把它作为基线或证据。

## 边界、未测项与风险

- 初始原包生成使用本地服务夹具模拟已领任务成功落盘；没有真实worker或模型API。改稿持久化与视频交接分别是实际ASGI HTTP请求，不是直接服务调用冒充。
- 前端当前没有`POST /revisions`执行按钮/客户端接线；本门按既定计划验证新后端HTTP端点与现有冻结前端状态/响应式证据，未声称浏览器完成改稿执行。
- 未执行生产/PostgreSQL、真实账号、付费模型、计费、外部服务、部署、上传或发布。
- 仅保留`python-jose datetime.utcnow()`弃用警告和pytest-asyncio默认loop scope警告；不影响当前断言，未在本门修改依赖。
