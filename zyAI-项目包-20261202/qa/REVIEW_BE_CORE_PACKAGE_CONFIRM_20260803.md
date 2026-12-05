# TKT-AI-101-QA｜BE-CORE内容包人工确认API独立复核

## 唯一结论：APPROVE

本结论只批准`POST /tasks/{task_id}/packages/{package_id}/confirm`人工确认门。严格空`{}`请求下，只有当前认证代理、当前任务、已成功target且合规事实一致的`ready_for_review`包可由服务端确认；不批准真正改稿、模型调用、计费、部署或发布。

## 冻结现场

- `backend/app/schemas.py`：`06DD82D18EE362CED9EDA434ADB00A5A7659CED8F96750457C1ED295F83ECA60`
- `backend/app/services/content_daily_tasks.py`：`3096D6D46CA16DBBC54F72C8ECB386AD73E48C2288539EB2365982EA68C71EBE`
- `backend/app/api/routes/content_marketing.py`：`14D5ECACC9EEC0E782501877034C8F3184E6BB970CCFD8AFAF257B1ACC331BB5`
- `backend/tests/test_content_daily_tasks.py`：`53FA080E78079F068539DE883A5ABBD7AEB0D92A3E0B8A4CED73B8979939270D`

复验前后四份SHA均精确匹配；backend/frontend未修改。

## 实现核对

- 请求模型继承`StrictRequestModel(extra="forbid")`且无业务字段；因此仅`{}`合法，缺体和任何额外归属、状态或时间字段均由FastAPI/Pydantic返回422。
- 路由只从`CurrentAgent`取得`agent_id`，路径提供task/package ID；服务先按当前代理和任务读取完整包树，跨代理、跨task和缺包均隐藏为404。
- 状态门只接受`succeeded`或`partial`任务、`succeeded` target，以及`status=ready_for_review`、`publishable=true`、空`blocked_claims`和数组型`actual_citations`的合规事实。
- `draft/evidence_required/compliance_blocked`、ready包预带时间、confirmed包缺时间、任务/target/合规错配和损坏父链均在写前409。
- 首次确认时间由`datetime.now(timezone.utc)`在服务端生成。条件更新同时限定package、agent、task、`ready_for_review`和`confirmed_at IS NULL`，写集合仅为`status=confirmed`和`confirmed_at`。
- 并发失败者回滚后重新读取已确认包；稳定重放直接返回完整详情，不改确认时间。
- 确认函数没有对`ContentCitation`、`ContentRotationRecord`、`ContentClaimEvidence`、`DailyContentTask`或target建立写对象；负责人用例另冻结rotation全列和task `updated_at`，并以`Base.metadata.sorted_tables`核对全部表行数不变。

## 动态与静态证据

- 环境：Windows PowerShell；CPython 3.12.10；pytest 8.3.5；Ruff 0.9.10；项目本地`backend/.venv`；一次性本地测试SQLite。未连接生产。
- `pytest backend/tests/test_content_daily_tasks.py -k package_confirm`：`5 passed, 26 deselected`；参数化覆盖`succeeded`与`partial`。
- `pytest backend/tests/test_content_daily_tasks.py backend/tests/test_content_marketing_contract.py`：`62 passed`。
- `pytest qa/test_be_core_package_confirm_gate.py`：`2 passed`；独立核对窄写集合及负责人测试的完整覆盖断言。
- 四份冻结业务文件Ruff：`All checks passed`；格式：`4 files already formatted`。
- QA独立入口Ruff与格式均通过；SHA256为`7011CFF2B3E0F7F275EF73BD681E365AC740674F5FA9090932F33C18886599AD`。

## 验收映射

- 合法：succeeded/partial各自并发两次加重放一次，三份响应完全相同、`confirmed_at`相同且非空；content、generation params、compliance、similarity、citations及citation计数保持原样。
- 零副作用：全表行数不变；rotation逐列不变；task状态与`updated_at`不变；服务源码无citation/rotation/claim/task/target写入口。
- 请求/归属：缺体422、额外字段422、未登录401、跨代理404、跨task404、缺包404，调用前后完整包响应和全表行数不变。
- 非法状态：三种不可确认包状态、两种时间错配、任务/target/合规错配全部409，包事实和全表行数不变。
- 损坏父链：跨task父包导致409，包状态、时间、损坏现场及全表行数均保持不变。

## 风险边界

- `python-jose`产生naive UTC弃用警告，`pytest-asyncio`提示未来fixture loop默认值变化；均未影响本门行为，应另票维护，不在当前门扩大范围。
- 未部署、未连接生产、未调用模型、未计费、未发布。

