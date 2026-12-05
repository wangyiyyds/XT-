# TKT-AI-101-QA — BE-GEN R3 独立复验

- 日期：2026-08-01（Asia/Shanghai）
- 结论：`APPROVE`
- 范围：只读复验 BE-GEN R3 冻结服务和测试；仅在 `qa` 新增独立反向测试与本证据。
- 排除：未修改 backend/frontend/design/deploy，未构建、部署、连接生产、调用真实模型或真实平台。
- 版本边界：项目不是 Git 仓库，不声称 branch/worktree；以冻结 SHA256 与命令结果追溯。

## 冻结 SHA

| 文件 | 期望 SHA256 | 复验 SHA256 | 结论 |
|---|---|---|---|
| `backend/app/services/matrix_generation.py` | `EAF06A6728DAC0E4C3C228D5A819D057E1727D1E02A334877B27FD29855B4CFD` | 同左 | PASS |
| `backend/tests/test_matrix_generation.py` | `2629B32A4E7472883970417D3AC5FAD1B4E408403B40D0B70030A02892D6EC39` | 同左 | PASS |

测试后再次核对两份 SHA，均未变化。

## 指定反向验证

独立入口：`qa/test_begen_r3_gate.py`，SHA256=`9D3985E7AA7C14BA694580C58E1502F12319639EAAB940654DBC2C633AAF1C23`。

1. 同一正文段包含“月薪可达一万元，完成课程即可包就业”，只有薪资主张具备已核验证据：结果仍为 `compliance_blocked`，唯一未取证项为 `employment_promise`。
2. 调用方完全省略 `claims`：薪资、就业率、就业承诺、招聘岗位、成功案例、限时名额六类正文分别被识别并阻止。
3. 游离 `claim_evidence` 不能支持自动发现的隐式主张；真实 citation 只保留 matched+used 且九字段完整的片段，unused 与字段不完整片段被过滤。

## 命令与结果

| 层级 | 命令摘要 | 预期 | 实际 | 结论 |
|---|---|---|---|---|
| 专项+独立QA | `pytest -q tests/test_matrix_generation.py ../qa/test_begen_r3_gate.py` | 全通过 | `21 passed` | PASS |
| 相关契约 | generation、compliance、contract、models、migration及独立QA | 全通过 | `69 passed` | PASS |
| 后端全量（首次） | `pytest -q` | 全通过 | `97 passed, 5 failed`；失败均为测试手机号验证码冷却返回429 | ENVIRONMENTAL_RETRY |
| 后端全量（冷却后复跑） | `pytest -q` | 全通过 | `102 passed, 162 warnings` | PASS |
| Ruff | 从 `backend` 运行 `ruff check . ../qa/test_begen_r3_gate.py` | 退出0 | `All checks passed!` | PASS |
| 格式 | 从 `backend` 运行 `ruff format --check` 检查冻结服务、冻结测试及独立QA | 退出0 | `3 files already formatted` | PASS |

全量首次失败仅由先前测试运行遗留的短信冷却窗口造成；相同业务源码在冷却后复跑全绿，因此不判为 BE-GEN 缺陷。162条警告均为既有 jose `datetime.utcnow()` 弃用警告，本门不越界修改。

## 正确性与复杂度判断

- R3 按标题和每个正文段复用 `HIGH_RISK_PATTERNS` / `HighRiskClaimType` 枚举全部命中类型；没有新增解析器、依赖、数据库、HTTP、模型或发布副作用。
- 明示同类型主张只覆盖对应类型；已取证薪资不会覆盖同段未取证就业承诺。
- `claim_evidence` 只保留显式 claim key；自动发现的隐式主张不能被游离证据预批准。
- Ponytail 复杂度审查：`Lean already. Ship.`

## 唯一决定

`APPROVE`：BE-GEN 结构化内容包纯服务 R3 冻结 SHA 通过独立 QA。本结论只批准当前纯服务门，不代表共享 API/持久化、轮换、四类改稿、转视频、前端、构建或发布完成。
