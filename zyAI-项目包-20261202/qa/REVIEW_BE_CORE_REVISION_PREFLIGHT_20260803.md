# TKT-AI-101-BE-CORE Gate 3 改稿预检API独立复核

## 唯一结论：APPROVE

本结论只批准`POST /tasks/{task_id}/packages/{package_id}/revision-preflight`的只读预检契约，不批准创建子包、持久化、排队、生成、模型调用、计费或发布。

## 核验结果

- 未登录返回401；A/B跨代理、跨task/package及不存在包均返回404，不泄漏归属事实。
- 损坏父链返回409并使用`CONTENT_TASK_INVALID_TRANSITION`；非法任务/target/package状态及缺`confirmed_at`返回409。
- `revision_type`只允许`condense`、`stronger_hook`、`audience_resonance`、`refresh`；非法类型返回422。
- 请求模型继承`StrictRequestModel(extra="forbid")`，客户端额外`agent_id`已动态验证422；其他归属字段同样在Schema边界拒绝。
- 同一合法请求连续两次均返回200且响应完全一致；请求前后逐表行数一致，包内容、生成参数、合规、相似度、状态、确认时间及任务更新时间均未变化。
- 响应模型把`persisted`、`queued`、`generated`固定为false，把`child_package_id`固定为null；实际响应逐字段匹配，不声称已排队或持久化。

## 独立执行

- `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_content_daily_tasks.py -k "revision_preflight"`：`4 passed, 19 deselected`。
- 同文件`-k "revision_preflight or package_read or corrupt_package_parent"`：`8 passed, 15 deselected`。
- Ruff `check --no-cache`：All checks passed。
- Ruff `format --check --no-cache`：4 files already formatted。

## 四文件SHA256

- `backend/app/schemas.py`：`3533C83948BACB3199276671EDFB13C7AD29F457E1D8527ED4BDC707980F4F52`
- `backend/app/services/content_daily_tasks.py`：`D6C1B2B5852D02661A1D393AC65F4E18570B14D137F685235EDCCD759DAF0BAA`
- `backend/app/api/routes/content_marketing.py`：`02E972EB3AB0DD743B4026C44134E5D5FF7964CA5D6851F5179EF453847C7B5D`
- `backend/tests/test_content_daily_tasks.py`：`0DC8D281224B18CD47895665F37DE8A6F372D299D2AC8989D9153A416132A2BC`

## 风险与边界

pytest仅出现既有`python-jose`使用`datetime.utcnow()`的弃用警告，不影响本门结论。未修改backend/frontend、未部署、未连接生产、未调用付费模型或执行真实发布。
