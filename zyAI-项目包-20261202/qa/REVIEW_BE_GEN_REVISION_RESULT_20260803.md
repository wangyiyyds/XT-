# TKT-AI-101-QA / BE-GEN可信类型化改稿结果独立复验

## 决定

**APPROVE**。该决定只放行冻结的BE-GEN纯结果候选；不代表子版本已写库、API已接线、模型已调用、已计费或已发布。

## 环境与冻结SHA

- Windows；CPython `3.12.10`；pytest `8.3.5`；Ruff `0.9.10`。
- `backend/app/services/matrix_revisions.py`：`129CFD19C631197130D1F5301E1A461637390C0A379AF336FA1F2A09E27E3369`
- `backend/tests/test_matrix_revisions.py`：`826B4FE7637C197AE9C84CDDEA51611CD5B5CFFBDBDFACE22C8E0C487898DCFD`
- 独立入口 `qa/test_be_gen_revision_result_gate.py`：`CD0978ACDEA93CAC8A53E97DAABD9FBE5D2B69F56A46E4C1BEFBA120B125CC2C`

## 命令、预期与实际

| 命令 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| `pytest -q qa/test_be_gen_revision_result_gate.py` | 四类型、合规、A/B、父链、citation、客户端字段和CAS边界通过 | `15 passed` | 0 |
| `pytest -q test_matrix_revisions.py test_matrix_generation.py test_matrix_compliance.py` | 负责人及相关纯服务回归通过 | `71 passed` | 0 |
| `ruff check` 两份冻结文件 | 无规则错误 | `All checks passed!` | 0 |
| `ruff format --check` 两份冻结文件 | 已格式化 | `2 files already formatted` | 0 |

独立入口首轮为14通过、1个QA断言失败：静态扫描把用于拒绝客户端计费字段的`billing`字符串误判成计费路径。根因确认后改为检查导入及可执行调用边界，最终15项重跑通过；该首轮失败不属于产品缺陷。

## 反向核对

- `condense/stronger_hook/audience_resonance/refresh`均重过结构化内容、真实citation及合规校验，不复用客户端正文或证据事实。
- refresh含“包就业”等高风险主张时返回`compliance_blocked`、`publishable=false`，同时保留与本次generation绑定的真实citation。
- A/B代理、intent的task/identity/playbook/parent、父链状态和citation generation任一错配均fail-closed。
- 客户端`agent_id`、`publish_now`、`content_json`、`parent_package_id`等身份、发布或覆盖字段统一拒绝。
- `RevisionResultCandidate`为冻结dataclass；父包输入不变。模块仅依赖契约、合规和结构化生成纯服务，不导入数据库、模型、API、HTTP、Celery、计费或发布路径。
- `persistence_facts.expected_parent_version`严格等于父包当前版本4，仅供后续事务CAS；结果中不存在`version`或`child_package_id`，未把它解释为子版本号。

## 后续边界

共享改稿持久化仍为`BLOCKED_BY_GATE`；必须由后续BE-CORE事务门决定子包版本、幂等、并发CAS及约束回滚。
