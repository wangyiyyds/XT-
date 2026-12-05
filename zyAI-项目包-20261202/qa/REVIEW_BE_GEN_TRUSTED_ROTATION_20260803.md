# TKT-AI-101-BE-GEN 可信轮换输出独立复核

## 唯一结论：APPROVE

本结论只批准`build_rotated_structured_content_package`的纯服务可信输出。共享成功事务是否拒绝旧`rotation=None`、是否写入`ContentRotationRecord`属于已激活的BE-CORE下一门，本结论不提前批准。

## 核验结果

- 候选与历史要求精确冻结字段集合：缺字段或额外正文/客户端字段均`GENERATION_ROTATION_FACTS_INVALID`。
- 候选、历史的`agent_id`必须等于认证agent；A/B错配均`GENERATION_ROTATION_OWNERSHIP_INVALID`。候选task与identity也必须等于服务端参数。
- 候选严格按输入顺序评估：重复候选保留为人工复核attempt，首个可用候选成为唯一selected；全部不可用时`GENERATION_ROTATION_NO_AVAILABLE_CANDIDATE`且不返回包。
- title/body中的伪造`angle_key/hook_key`不进入轮换事实；候选额外`client_title`直接拒绝。
- selected generation必须等于内容generation；每条真实citation的`generation_id`必须等于selected generation，否则分别fail-closed。
- 旧`build_structured_content_package`返回`rotation=None`与空`rotation_attempts`，保持明确非可信输出；新入口返回冻结dataclass及完整attempt链。
- `persistence_facts`键集合与`ContentRotationRecord`除`id/package_id/created_at`外的模型列严格相等；调用方只需补服务端新包`package_id`，不应重算指纹或相似度。

## 独立执行

- `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider backend/tests/test_matrix_generation.py`：21 passed。
- 生成/轮换/合规相关三文件：44 passed。
- `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider qa/test_be_gen_trusted_rotation.py`：9 passed。
- Ruff check：All checks passed；format check：2 files already formatted。

## 冻结SHA256

- `backend/app/services/matrix_generation.py`：`D8B134EA7AAE95D4A28BF86DB38D504BCC7E66DCDDD25BE301A70059F42A9ACA`
- `backend/tests/test_matrix_generation.py`：`00AEE7CE059ACB07DC980B379CFCB32F2280FA5156DE2BECAEDBB75CA4B4AF77`
- QA独立入口：`3CADE124A6E2E57E77E524448C571C7B0EAFA0D46E8801F319E4C342B3F9A4C9`

## 依赖与风险边界

串行复核前曾并行启动两个pytest，因共享SQLite同时建表产生环境级`table agents already exists`；改为串行后BE-GEN专项全绿。共享成功落库的两条rotation相关用例当前仍失败：旧`rotation=None`未被消费方拒绝、`ContentRotationRecord`尚未写入。该事实与Tickets中BE-CORE正在实施的独立两文件门一致，不是本冻结BE-GEN两文件缺陷；必须在下一联合事务QA通过前保持未放行。

未修改backend/frontend；未部署、连接生产、调用付费模型或执行真实发布。
