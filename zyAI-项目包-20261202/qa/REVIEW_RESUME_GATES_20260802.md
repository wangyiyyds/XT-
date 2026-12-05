# TKT-AI-101-QA 恢复后三门独立复核

时间：2026-08-02 04:51 +08:00  
环境：Windows；Python 3.13.11；Node 24.14.0；未安装依赖、未连接生产、未调用模型。业务源码全程只读。

## BE-CORE PACKAGE-READ

### 唯一结论：REVISE（验收环境）

唯一缺口：恢复可执行的 Python 3.11 兼容测试环境后，必须重新运行 PACKAGE-READ 定向测试；当前不得用静态检查替代功能 PASS。不是业务代码缺陷，不要求负责人修改四文件。

- 四文件现场与已批准冻结 SHA 完全一致：
  - `schemas.py`: `38273313EE29219EEEAF112AEA10E042C550E95AF21A8AC61A224EFCFE325765`
  - `content_daily_tasks.py`: `43C844C0993EC1C125700FCC872E392FB9F3B5832C2181D2A6A39D3D2E58EE93`
  - `content_marketing.py`: `16C584698CE8B40C8B2F713948644B1A7FDA1F6A50FAD87D25DBBB141A3D940C`
  - `test_content_daily_tasks.py`: `A6C1A662D42308DE8992EEA2CBEA46F1031A47CB3F946F6A0417700E1E80E8E1`
- 覆盖核对：两个认证只读接口、task `not_loaded/null`、A/B及跨task/package隔离、稳定分页/跨页父链、损坏父链fail-closed、单包真实citation、身份白名单、请求前后零写入均仍在冻结测试中。
- 实际环境：`.venv/Scripts/python.exe`不存在；`py -0p`仅列出Python 3.13.11。未安装依赖，未运行pytest。
- 历史 `4 passed, 15 deselected` 证据保留，但不冒充本次环境的功能复跑。

## BE-GEN VIDEO-HANDOFF

### 唯一结论：APPROVE

- 冻结 SHA：service `66D31306672A6EF40829E92DC1D285701B77011D636EBB9D4281AB57EFE57CDB`；owner test `79B14B352486D082DF172D573DFF3AC7934463FDF8B1D10ED2B6760B9C244E08`。
- 命令：`py -3.13 qa/test_video_handoff_gate_stdlib.py`；实际：`10 checks passed`。
- 预期/实际：confirmed包仅产生确定性的`requires_script_plan`纯意图；重复调用等值且输入零修改；package/task/identity任一跨代理、跨task、未确认、已有script以及客户端发布/计费字段均fail-closed。
- 零副作用边界：不创建Script/VideoTask，不进入计费、模型、调度或发布；不放行共享API和真实视频链路。
- QA入口SHA：`DDE4B31CB76E8B5C8ECA09FDFE139F7793B4DAAF4FA637B05B9B7B2E7C37765C`。

## FE 幂等R3/R4原子持久化

### 唯一结论：APPROVE

- 冻结 SHA 与既有R4批准现场一致：util `8F294088FAF195B036BFED666644644BA00E0361170B140C4983F7FE1A81F2C9`；owner test `5113CBCCAA450262B5E43C1F0D0CCA8CF47B2EA17F7D5C7F29BC88D24BE69396`。
- 命令：`py -3.13 qa/test_fe_idempotency_r3_static.py`；实际：`7 checks passed`。
- 预期/实际：首次意图只调用一次`setItem`写完整JSON；不存在空`{}`探针；写入发生在返回意图之前，异常fail-closed。
- 当前Node动态入口因`frontend/node_modules`缺失、找不到TypeScript而未运行；未安装依赖。批准仅限冻结源码原子写门，不放行真实接口、三宽运行、typecheck或build。
- QA入口SHA：`A04AE63F43DA020BF19620FD765EE2AF2843FF3771AE83AC7FC936829E8E9FEB`。

## 风险

- BE-CORE仍需Python 3.11兼容环境做本轮功能复跑。
- FE本轮只有冻结哈希+源码门，动态owner test、typecheck、build及375/390/428均保持未执行。
- 三门均未触碰生产、付费模型、部署或业务源码。
