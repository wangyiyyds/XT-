# TKT-AI-101-QA 恢复后三门独立复核 R2

时间：2026-08-02 10:18 +08:00  
环境：Windows；后端项目专用 CPython 3.12.10 64位；Node 24.14.0；前端锁定依赖已恢复。业务源码只读，未连接生产、调用付费模型、部署或发布。

## BE-CORE PACKAGE-READ

### 唯一结论：APPROVE

- 从`backend`权威目录执行：`.venv/Scripts/python.exe -m pytest -q tests/test_content_daily_tasks.py -k "package_read or partial_task_package_read or corrupt_package_parent"`。
- 实际：`4 passed, 15 deselected`；77条既有JWT `datetime.utcnow`弃用告警。
- Ruff与格式：四个冻结文件全部通过。
- 覆盖：两个认证只读接口、task引用`not_loaded/null`、A/B与跨task/package隔离、父链、单包真实citation、partial真实包及请求前后零写入。
- 冻结SHA：schemas `38273313EE29219EEEAF112AEA10E042C550E95AF21A8AC61A224EFCFE325765`；service `43C844C0993EC1C125700FCC872E392FB9F3B5832C2181D2A6A39D3D2E58EE93`；route `16C584698CE8B40C8B2F713948644B1A7FDA1F6A50FAD87D25DBBB141A3D940C`；test `A6C1A662D42308DE8992EEA2CBEA46F1031A47CB3F946F6A0417700E1E80E8E1`。
- 边界：只批准PACKAGE-READ，不放行写入、Worker、LLM、计费、视频或发布。

## BE-GEN VIDEO-HANDOFF父链

### 唯一结论：APPROVE

- 独立QA先复现当前包把自身`package_id`作为父节点仍被接受；负责人随后最小修订为父链已访问集合从当前`package_id`开始，并补同一反例。
- 负责人专项：`35 passed`；QA标准库动态门：`12 checks passed`。
- Ruff lint与format：两文件全部通过。
- 覆盖：confirmed纯意图、重复零副作用、A/B与identity归属、跨task、缺失/跨代理/循环/重复/当前包自环父链、未确认、已有script以及客户端计费/发布字段均fail-closed。
- 最终SHA：service `C7FB5C706CBD14330B45330A5AAE66EB5665131AA10CF1BCE71C7F60D52D7FE7`；owner test `2A914C05E84FB5C8875663D05B463D64C6215087907471482BDC023EB767B198`；QA动态门 `532C32257B7A77E53ADF96CB06F1B3B0A42C0508E7FC02B8A38EE16CAECE0829`。
- 边界：只批准confirmed package→`requires_script_plan`纯意图；不放行共享API、Script/VideoTask、模型、计费、调度或发布。

## FE幂等、typecheck、build与三宽

### 唯一结论：REVISE

唯一缺口：当前冻结实现没有与本版本绑定的375/390/428真实页面运行测量或截图；源码中的`overflow-x: clip`和窄屏媒体查询不能替代`scrollWidth/clientWidth`、遮挡及44px热区实测。

- 幂等动态入口：`node frontend/scripts/test-idempotency-intent.mjs`，`32 passed`。
- QA源码门：`qa/test_fe_task_gate_static.py`为`6 passed`；`qa/test_fe_idempotency_r3_static.py`为`7 checks passed`。
- typecheck：`corepack pnpm --dir frontend run typecheck`退出0。
- production build：Vite转换997 modules并成功输出；未部署、未上传。
- 已通过事实：单次完整`setItem`、写失败零空探针、A/B账户键隔离、引用占位不冒充真实0、当前静态响应式守卫存在。
- 最小修订：提供当前真实create/task页面在375/390/428的可复核运行入口、`scrollWidth <= clientWidth`、固定/底部操作不遮挡、关键恢复操作热区≥44px及截图；不得用设计原型图替代。
- 当前SHA：util `8F294088FAF195B036BFED666644644BA00E0361170B140C4983F7FE1A81F2C9`；owner test `5113CBCCAA450262B5E43C1F0D0CCA8CF47B2EA17F7D5C7F29BC88D24BE69396`；QA静态 `088AA5635FD31B8F88848DD7CAABE4EFE88D3A60529CF320CCFC03A993122BF3`；QA原子门 `A04AE63F43DA020BF19620FD765EE2AF2843FF3771AE83AC7FC936829E8E9FEB`。

## 风险与边界

- BE-CORE仅PACKAGE-READ门通过；后续共享写入和真实接口集成仍按独立门。
- BE-GEN父链门已通过；FE三宽证据保持唯一退回项，补齐前不得放行对应页面门。
- 未运行生产数据库、真实账号、付费模型、视频生成、部署或发布。
