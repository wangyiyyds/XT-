# TKT-AI-101-QA / BE-CORE视频交接只读API独立复验

## 决定

**APPROVE**。该决定只放行冻结的 confirmed 内容包视频交接意图只读 API；不代表已创建 Script、VideoTask、已排队、已生成、已计费或已发布。

## 环境与冻结SHA

- Windows；CPython `3.12.10`；pytest `8.3.5`；Ruff `0.9.10`。
- `backend/app/schemas.py`：`1D675703E35B7F7BF952CD6A8FDC3C4DDE5AC5F05B45E99128EEE1D7C31D11CF`
- `backend/app/services/content_daily_tasks.py`：`43DAD0E3D34CFBD675E7F3A1030D3C2C7C7E3FB4B3AB61F2959146F70761B5DF`
- `backend/app/api/routes/content_marketing.py`：`01DA6C438A7E2A2A02FDDE8532402A6F86E1859D5797E92A9B298127BBF6A8ED`
- `backend/tests/test_content_daily_tasks.py`：`7EF082BA4FD7EED21162DF1411E552F60B7953D86E8FA0FAF74D579761F44507`
- 独立入口 `qa/test_be_core_video_handoff_api_gate.py`：`7F8EF4286AB7E0DAC471E7525E3DEC0ACDE9691B48F6035236F2C7AE8BD5FF3E`

## 命令、预期与实际

| 命令 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| `pytest -q qa/test_be_core_video_handoff_api_gate.py` | 冻结、只读实现和负责人覆盖映射通过 | `3 passed` | 0 |
| `pytest -q tests/test_content_daily_tasks.py -k video_handoff` | 认证、范围、损坏事实、重复GET和全表零写入通过 | `4 passed, 31 deselected` | 0 |
| `pytest -q tests/test_content_daily_tasks.py tests/test_content_marketing_contract.py tests/test_matrix_video_handoff.py` | 相关联合回归通过 | `101 passed` | 0 |
| `ruff check` 四份冻结文件 | 无规则错误 | `All checks passed!` | 0 |
| `ruff format --check` 四份冻结文件 | 全部已格式化 | `4 files already formatted` | 0 |

## 反向核对

- 路由由 `CurrentAgent` 派生代理身份；未登录401，A/B跨代理、跨task/package和不存在包均404。
- 仅 `partial/succeeded` 任务、`succeeded` target、`confirmed` 包且 `confirmed_at` 存在时返回意图；target、identity或父链损坏均409并停止输出。
- 两次GET返回完全相同的严格响应；固定 `persisted/script_created/video_task_created/queued/generated=false`，`requires_script_plan=true`。
- 动态测试在调用前后比较所有表完整行内容；成功、401/404、409及父链损坏路径均零变化。
- 只读服务函数不含commit/flush/execute/add/delete，不构造Script或VideoTask；本次未启动模型、计费、队列、视频生成或发布路径。

## 风险

54/562条相关运行警告来自`python-jose`内部`datetime.utcnow()`弃用提示，不影响本门断言。默认`backend/.local/test.db`不可被多个pytest进程并发复用；本轮执行前已确认无其他近期pytest进程。
