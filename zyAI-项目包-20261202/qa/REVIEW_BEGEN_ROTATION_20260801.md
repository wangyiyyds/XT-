# TKT-AI-101-QA — BE-GEN 生成与轮换冻结门

- 日期：2026-08-01（Asia/Shanghai）
- 唯一结论：`APPROVE`
- 范围：R3结构化内容包与纯轮换服务；业务源码只读。

## 冻结证据

| 文件 | SHA256 | 结果 |
|---|---|---|
| `backend/app/services/matrix_generation.py` | `EAF06A6728DAC0E4C3C228D5A819D057E1727D1E02A334877B27FD29855B4CFD` | 精确匹配 |
| `backend/tests/test_matrix_generation.py` | `2629B32A4E7472883970417D3AC5FAD1B4E408403B40D0B70030A02892D6EC39` | 精确匹配 |
| `backend/app/services/matrix_rotation.py` | `4013F26D73A3754AE760CB86C41C0B5D5AF34DE693A9FA574E50428A37134603` | 精确匹配 |
| `backend/tests/test_matrix_rotation.py` | `03AE479110B532FEAFF2BD9C5030871946AB401A8CBBB0DFD75BA4CC22C0DA4E` | 精确匹配 |

独立轮换反向入口：`qa/test_begen_rotation_gate.py`，SHA256=`08D24461BB7F5E54B260940E444F4BA9E12A7A5C058639456023D66FD8991621`。

## 复验事实

- 同段多风险：已取证薪资不遮蔽未取证就业承诺。
- citation：只有matched+used且字段完整的真实片段保留；知识库选择、unused、不完整片段和游离证据均不能冒充事实。
- 同日撞题：稳定产生`SAME_DAY_TOPIC_COLLISION`并要求人工复核。
- 近期相似：达到8000阈值稳定产生`RECENT_HIGH_SIMILARITY`。
- 缺事实：候选缺字段为`ROTATION_FACTS_INCOMPLETE`；历史缺字段为`ROTATION_HISTORY_INCOMPLETE`，均fail-closed。
- A/B边界：纯轮换函数不读取数据库、Token或代理数据，也不返回历史记录；独立测试证明跨代理历史若被调用方错误混入会污染判定。因此本门只批准纯算法，认证调用方必须按登录代理预过滤`recent_records`，A/B持久化隔离仍属于后续共享接线门，未被误报完成。
- 副作用：源码只使用标准库日期、哈希和纯数据结构，无HTTP、数据库、LLM、计费、发布或平台调用。

## 执行结果

- generation、compliance、rotation及两份独立QA：`43 passed`。
- Ruff：`All checks passed!`。
- 格式：`6 files already formatted`。
- Ponytail：复用标准库`hashlib.sha256`与既有纯服务，无多余抽象；`Lean already. Ship.`

本`APPROVE`不批准真实模型、共享API/持久化A/B接线、改稿、转视频、构建、部署或发布。
