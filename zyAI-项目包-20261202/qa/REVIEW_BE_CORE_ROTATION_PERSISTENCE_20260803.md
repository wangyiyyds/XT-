# TKT-AI-101-QA｜BE-CORE可信轮换同事务持久化独立复核

## 唯一结论：APPROVE

冻结实现满足唯一验收问题：每个新内容包在成功事务中恰好写入一条`ContentRotationRecord`，字段直接取自BE-GEN批准的`persistence_facts`并仅补服务端生成的`package_id`；不重算指纹、相似度或其他轮换事实。

## 冻结现场

- `backend/app/services/content_daily_tasks.py`：`6B50A41DC82E455016E3645DEEC20C306C6B68E2FD091F2A67A35F86E2455664`
- `backend/tests/test_content_daily_tasks.py`：`7416EA8043B61E7922DC65CB7DCE9ABF621AB15A3759C4FAE7E50CE49A84D9B3`
- `backend/app/services/matrix_generation.py`：`D8B134EA7AAE95D4A28BF86DB38D504BCC7E66DCDDD25BE301A70059F42A9ACA`
- `backend/tests/test_matrix_generation.py`：`00AEE7CE059ACB07DC980B379CFCB32F2280FA5156DE2BECAEDBB75CA4B4AF77`

## 验收覆盖与实际结果

- 正常路径：两名目标各生成一个新package、两条citation和两条rotation；rotation的`package_id`集合与新package集合严格相等，全部`persistence_facts`逐字段原样一致。
- fail-closed：`rotation=None`、轮换agent跨A/B、task错配、identity错配、日期错配、selected rotation不在attempt链、`requires_manual_review=true`均返回`CONTENT_TASK_INVALID_TRANSITION`；每次前后任务响应与全表行数一致。
- 并发/重复：两个并发完成仅一个成功，后续重放继续拒绝；最终package、citation、rotation均恰好一条。
- 约束异常：`similarity_score_minor=10001`触发数据库约束异常，任务、target、package、citation、rotation及其他表全部回滚到调用前状态。
- 历史成功target：重试完成只为本次新package落一条rotation，不重写历史package；完整文件回归覆盖该路径。

## 环境、命令、预期与实际

- 环境：Windows PowerShell；CPython 3.12.10；pytest 8.3.5；Ruff 0.9.10；项目本地`backend/.venv`；一次性本地测试SQLite。未连接生产。
- 五项定向：运行五个rotation/shared-success节点；预期5项通过且无残留，实际`5 passed`。
- 共享文件全量：`python -m pytest -q -p no:cacheprovider backend/tests/test_content_daily_tasks.py`；预期全绿，实际`26 passed`。
- BE-GEN/QA相关回归：`python -m pytest -q -p no:cacheprovider backend/tests/test_matrix_generation.py qa/test_be_gen_trusted_rotation.py`；预期全绿，实际`30 passed`。
- 联合最终复跑：上述三个文件同进程串行执行；预期56项通过，实际见最终验收记录。
- 静态门：对四个冻结业务文件及QA可信轮换测试执行Ruff check/format check；预期零问题且格式稳定。首次format check仅发现既有QA测试需规范化，已只格式化`qa/test_be_gen_trusted_rotation.py`；复跑为`All checks passed`、`5 files already formatted`。

## 风险边界

- 本结论只批准BE-CORE共享成功事务消费可信轮换事实，不批准真实Worker、模型调用、计费、部署或发布。
- pytest报告的`python-jose` naive UTC弃用警告不影响本门行为，但应由独立依赖维护Ticket处理，不在本门扩大范围。
- 未修改backend/frontend；仅更新QA测试格式与QA证据。

