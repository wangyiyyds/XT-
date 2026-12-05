# TKT-AI-105 本地发布包复验

## 决定

`APPROVE_UPLOAD_GATE`

## 功能与构建门

- 后端在`deployments/TKT-AI-105/test-runtime/backend`隔离副本和一次性SQLite上执行：`266 passed`；默认`backend/.local/test.db`的时间戳保持`2026-08-03 04:40:27 UTC`，SHA256保持`AB7374D12276D9B35AD92590DA550A7CE673E0A7CE5EDA45679BFEC71ACB655D`。
- 后端Ruff规则检查：`All checks passed`。
- 前端8组冻结脚本：32+1+30+19+42+15+26+88=`253`项全部通过。
- 前端应用与Node配置严格类型检查：均exit 0；构建信息写入本票隔离目录。
- 前端生产构建：Vite `998 modules transformed`，exit 0；输出只在`deployments/TKT-AI-105/test-runtime/frontend-build`。

## 已知非阻塞格式债务

全后端`ruff format --check`返回28个“would be reformatted”。该问题在`qa/BASELINE_TEST_RELEASE_20260803.md`已记录为26个既有全目录格式债务；本轮没有格式化或改动冻结业务源码。此前每个冻结功能门对其最小文件集的格式检查均已通过，且本轮全量功能测试、Ruff规则和冻结SHA一致，因此项目经理决定不把纯格式债务扩大为生产代码改写；作为后续维护风险保留，不将失败退出码误报为通过。

## 最小发布包

- 首轮预检枚举误含15个`frontend/evidence`文件和6个`backend/.ruff_cache`文件；两类均不是生产输入，已纠正并排除。
- 最终文件：161个，1,814,821字节；`.env`、`.local`、`.venv`、缓存、`node_modules`、`dist`、evidence、数据库、私钥类路径命中0。
- `source-files.sha256`（跨平台LF规范化）：`1239D3898F5BFBA0B8968D820B279B2568458E751504014573AF2873FDF04CBB`。
- `TKT-AI-105-RC1.zip`：487,775字节；首个Windows ZIP因条目使用反斜杠被服务器解压门拒绝且未进入应用目录，随后生成可移植ZIP；最终161条目、反斜杠条目0，SHA256=`529C6A4A085C9B6A72BA893EF5035220CBA2BE852335658AF627FD6DB636E95A`。
- 独立解压复算：161/161匹配，禁止项0。

允许上传唯一ZIP与sidecar；上传不等于允许切换。必须先完成服务器代码、PostgreSQL和受限配置备份并通过回滚材料门。
