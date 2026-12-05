# TKT-AI-104 synthetic A/B fixture

> **SYNTHETIC TEST DATA ONLY.** 本目录中的代理、任务、内容、引用、改稿和 Script 交接均为本地结构测试数据，不是真实账号、真实案例、真实生成结果、真实引用或平台操作记录。

## 内容

- `fixtures.json`：唯一数据入口，包含两个彼此隔离的合成代理及任务。
- `validate_fixture.py`：仅用 Python 标准库执行结构、归属、父链、引用与零副作用校验。
- `test_validate_fixture.py`：校验器专项与反向测试，不导入后端、不访问数据库。
- `SHA256SUMS.txt`：上述三个文件和本说明的 SHA256 清单；清单本身不递归计入。

数据覆盖：A/B 代理与任务、原始内容包、四类改稿 `condense`、`stronger_hook`、`audience_resonance`、`refresh`、真实引用字段边界、一个仅需后续 ScriptPlan 的交接意图，以及八项明确预期结果。`refresh` 含一条刻意构造的合成高风险声明，预期必须保持 `compliance_blocked`。

## 来源与边界

字段形状只复用以下已冻结纯服务契约，读取时未修改这些文件：

- `backend/app/services/content_marketing_contract.py`：actual citation 的 9 个事实字段。
- `backend/app/services/matrix_revisions.py`：四类类型化改稿与父包不可变边界。
- `backend/app/services/matrix_video_handoff.py`：仅表达 `requires_script_plan=true` 的纯交接意图。

“选过知识库”不等于“实际引用”。只有实际检索/生成链路标记为已使用、且 `used_fragment_count >= 1` 的事实才可进入 `actual_citations`；仅命中但未使用的片段在本夹具中明确排除。本数据中的 source label 和 excerpt 都带 `SYNTHETIC`，仅用于验证字段和边界，不能作为任何现实主张的证据。

## 本地校验

在本目录运行：

```powershell
& '..\..\..\backend\.venv\Scripts\python.exe' .\validate_fixture.py
& '..\..\..\backend\.venv\Scripts\python.exe' .\test_validate_fixture.py
```

校验只读取本目录文件，不加载 FastAPI/SQLAlchemy，不访问 `backend/.local/test.db` 或其他数据库，也不调用 API、模型、计费或发布能力。

## 限制

- 合成 ID 只在此夹具内有意义，不可导入生产或映射到真实用户。
- 内容与 citation excerpt 不是模型生成证据，也不证明任何真实业务结论。
- 数据包不创建或持久化任务、内容包、Script、VideoTask；Script 交接仅是预期意图。
- 数据包不覆盖共享 API、数据库事务、前端渲染、真实模型响应或平台发布；这些需由各自获批 Ticket 独立验证。
