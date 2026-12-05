# PACKAGE-READ 四文件门独立复核

## 唯一结论：APPROVE

冻结SHA256：

- `backend/app/schemas.py`: `38273313EE29219EEEAF112AEA10E042C550E95AF21A8AC61A224EFCFE325765`
- `backend/app/services/content_daily_tasks.py`: `43C844C0993EC1C125700FCC872E392FB9F3B5832C2181D2A6A39D3D2E58EE93`
- `backend/app/api/routes/content_marketing.py`: `16C584698CE8B40C8B2F713948644B1A7FDA1F6A50FAD87D25DBBB141A3D940C`
- `backend/tests/test_content_daily_tasks.py`: `A6C1A662D42308DE8992EEA2CBEA46F1031A47CB3F946F6A0417700E1E80E8E1`

## 核验事实

- 两个接口均由认证代理身份派生归属：`GET /tasks/{task_id}/packages`与`GET /tasks/{task_id}/packages/{package_id}`；未登录401，A/B、跨task及跨package均404。
- task响应固定为`citation_state=not_loaded`、`citations=null`、`actual_citation_count=null`；只有单包详情按真实citation行返回`loaded`和确定数量。
- 列表先加载并校验该task完整父链，再按target ordinal、version、id稳定排序分页，因此父节点跨页仍可验证；跨task父、自己为父、逆版本父及跨身份父统一409 fail-closed。
- 详情citation按`package_id + agent_id`过滤并稳定排序，不从知识库快照、正文或其他包推断；身份响应由显式profile/account字段白名单构造，token、platform_uid等敏感快照字段不泄漏。
- 专项用例在请求前后核对task时间、身份快照及包/citation计数，确认只读路径零写入；partial只返回真实存在的包行。

专项命令：`.venv/Scripts/python.exe -m pytest -q tests/test_content_daily_tasks.py -k "package_read or partial_task_package_read or corrupt_package_parent"`；结果`4 passed, 15 deselected`，未运行无关全量。

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / PACKAGE-READ-REVIEW
status: Review
progress: 完成PACKAGE-READ四文件独立只读复核，唯一结论APPROVE。
files_touched: qa/REVIEW_PACKAGE_READ_20260802.md; qa/TRACEABILITY_MATRIX.md
tests_run: PACKAGE-READ最小专项4 passed、15 deselected；未跑无关全量。
evidence: 两认证只读接口、task not_loaded/null、A/B及跨task/package隔离、稳定分页与跨页父链、损坏父链fail-closed、包级citation、身份白名单和零写入均通过；四文件SHA如上。
risks_or_blockers: 仅第三方JWT datetime.utcnow弃用告警；本门不放行改稿写入、Worker/LLM、计费、视频或发布。
decision_needed: APPROVE。
next_action: 停在Review，等待项目经理下一门。
```
