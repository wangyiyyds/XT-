# TKT-AI-101-BE-GEN 结构化内容包纯服务独立复核

- 时间：2026-08-01（Asia/Shanghai）
- 决定：`REVISE`
- 唯一缺陷：最终IR中的高风险文本可在调用方漏传 `claims` 时绕过合规阻断。
- 范围：业务源码只读；本记录和反向测试仅位于 `qa`。

## 冻结审查对象

- `backend/app/services/matrix_generation.py` SHA256 `B4124A11A7D50E442E78A89CB1CA58B49809A3663C170B5A90EC45E95E6A26F1`
- `backend/tests/test_matrix_generation.py` SHA256 `0AB8C0FCC0ABD36FAE96E95B47B59C4756EF1B5B5D3EB6EE4BED915042F71B7B`

## 已接受证据

- 输入标题与正文会去除首尾空白，空标题、超长标题和空正文被拒绝。
- 平台无关IR精确为 `title`、`body_sections` 两个键，无抖音、快手、视频号等平台字段。
- matched但unused的检索片段不进入citation；实际引用复用已批准的完整字段过滤。
- 服务仅导入Python标准库、冻结内容契约和纯合规服务；没有API、数据库、HTTP、模型、队列或发布调用。
- Ponytail复杂度检查未发现应删除的工厂、接口、包装层或新依赖；正确性缺陷不由复杂度审查豁免。

## 唯一缺陷与复现

`build_structured_content_package()` 的 `claims` 默认为空，合规只检查该参数，不核对最终 `title/body_sections`。以下输入包含明确无证据就业承诺，但实际返回 `ready_for_review`、阻断数0：

```python
build_structured_content_package(
    title="就业信息说明",
    body_sections=["完成课程即可包就业。"],
)
```

- 独立入口：在 `backend` 运行 `..\.venv\Scripts\python.exe -m pytest -q ..\qa\test_matrix_generation_review.py`。
- 当前结果：`1 failed`；期望 `compliance_blocked`，实际 `ready_for_review`。
- 风险：模型或任何内部调用方漏报、少报claims时，高风险文本可以进入可审状态，违反“无真实证据的就业承诺必阻止”。
- 唯一修订要求：结构化内容包边界必须确保最终IR中的可识别高风险主张不能因claims缺失或漏报而进入 `ready_for_review`，并把本反向场景加入业务专项测试。

## 已执行测试

- 专项：`tests/test_matrix_generation.py` → `5 passed in 1.34s`。
- 相关：契约＋合规＋结构化内容包 → `49 passed in 1.32s`。
- 全量：复用 `qa/run_baseline.ps1` → 25个唯一测试编号；后端 `88 passed, 162 warnings in 23.97s`；前端typecheck通过；总退出码0。
- Ruff：目标服务/测试检查通过；格式检查为 `2 files already formatted`。
- QA反向：`qa/test_matrix_generation_review.py` → `1 failed`，稳定复现唯一缺陷。

## 继续阻断

共享API/数据库接线、真实模型、队列执行、平台发布和生产操作全部继续 `BLOCKED_BY_GATE`。

## R2 修正复验

- 时间：2026-08-01 17:42:25 +08:00（Asia/Shanghai）
- 决定：`REVISE`
- 已修复：标题/正文漏传 `claims` 的单一高风险主张会生成隐式 claim 并阻断；显式同类 claim 加完整 verified evidence 可通过；游离 evidence 不预放行隐式 claim；含糊显式 claim 不覆盖正文；隐式键冲突稳定追加后缀。
- 新冻结对象：
  - `backend/app/services/matrix_generation.py` SHA256 `45E609AA7351B645C3981CD99C9F9F5F8B286AC2B3128EE9D8AA4F806416AF34`
  - `backend/tests/test_matrix_generation.py` SHA256 `C852086C8E10CB2DB6FD03382B4DB378FC7FF56CF7E93EF345EB771C6CFA6807`
  - `qa/test_matrix_generation_review.py` SHA256 `1AA404FABF20A3F613FCEEDC8425B19BB177BDD2CDC94D87FF5841DD2E06E269`
- 唯一缺陷：同一标题或正文段落包含多类高风险主张时，`classify_high_risk_claim()` 只返回第一类。若第一类由显式 claim 和 evidence 覆盖，整段会被视为已覆盖，后续未取证风险类型不会生成隐式 claim。
- 稳定复现：正文 `月薪可达一万元，完成课程即可包就业。` 只声明并验证薪资 claim；实际返回 `ready_for_review` 且无阻断项，未取证 `employment_promise` 被漏放行。
- 最小失败入口：`python -m pytest -q ..\qa\test_matrix_generation_review.py` → `1 failed, 1 passed`，失败为 `test_supported_claim_cannot_mask_a_second_unsupported_risk_type`。
- 相关绿线：契约＋合规＋结构化内容包业务专项 `55 passed in 1.32s`；Ruff检查通过，4个目标文件格式检查通过。未重复运行全量。
- citation/IR与副作用：实际引用仍只保留 matched＋used 的完整字段；平台无关IR仍只有 `title/body_sections`；未发现数据库、HTTP、模型、队列或发布副作用。
- 唯一修订要求：最终IR扫描必须识别同一文本中的每一种高风险类型，并仅让对应显式 claim 的真实 evidence 覆盖同类主张；一个已验证类型不得遮蔽同段其他未验证类型。
