# TKT-AI-101-FE PACKAGE-READ 前端门预置记录

## 当前结论：BLOCKED_BY_GATE

此状态仅表示FE尚未交付，不是功能失败或`REVISE`。R4三宽门继续保持`APPROVE`。

## 冻结契约

- task响应必须为`citation_state=not_loaded`、`citations=null`、`actual_citation_count=null`；不得把未加载显示成真实0条。
- 列表接口为`GET /tasks/{task_id}/packages`，只平铺版本节点，不混入包详情或citation。
- 详情接口为`GET /tasks/{task_id}/packages/{package_id}`，仅该层返回`citation_state=loaded`及包级真实citation。
- A/B代理、跨task/package按404隐藏；损坏父链按409 fail-closed；知识库选择快照不得冒充实际引用。
- 页面交付需覆盖加载、空、失败、partial及375/390/428，且无横向溢出、无底栏遮挡、可恢复操作热区至少44px。

## 最小反向入口

命令：`backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider qa/test_fe_package_read_gate.py`

当前实际：`2 failed`，唯一原因集合为：

1. `frontend/src/api/contentMarketing.ts`尚无packages列表/详情接线。
2. `frontend/evidence/TKT-AI-101-FE-PACKAGE-READ/package-read-runtime.json`尚未交付。

待FE提交后使用同一入口复验；运行材料必须声明未使用生产数据和付费模型，并附三宽截图SHA。矩阵校验当前为`34 unique test IDs`。
