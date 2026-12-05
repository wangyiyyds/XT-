# TKT-AI-105 发布前门禁

## 当前决定

`APPROVE_BACKUP_GATE`

本地冻结输入、服务器唯一性、目标目录、磁盘、智营容器、端口基线和正式站健康均已通过。已取得阿里云 Workbench 免密服务器会话并完成只读核对，允许进入原站代码、数据库和受限配置备份门。尚未读取生产配置正文、停止容器、覆盖、重建或部署。

## 已通过

- `TKT-AI-104-QA`最终manifest SHA256为`CFF6FEA2A71F5127E8479A4980F54A77DD4C9AEDD79D3939D608C4CC648AF47E`。
- BE/FIXTURE/FE/UI四份生产者manifest均与最终manifest一致。
- 19个声明文件存在且SHA256全部匹配；权威前后端冻结来源未漂移。
- 首轮枚举曾误计15个前端证据文件和6个后端`.ruff_cache`文件；已在生成发布包前纠正。最终最小生产输入为161个文件、1,814,821字节；有序文件哈希清单经跨平台LF规范化后的摘要为`1239D3898F5BFBA0B8968D820B279B2568458E751504014573AF2873FDF04CBB`。首个Windows ZIP因条目使用反斜杠被服务器解压门拒绝，未进入应用目录；已替换为161条目、反斜杠条目0的可移植ZIP，摘要为`529C6A4A085C9B6A72BA893EF5035220CBA2BE852335658AF627FD6DB636E95A`。
- `.env`、`.local`、`.venv`、缓存、`node_modules`、`dist`、SQLite/DB、私钥文件等禁止路径命中0。
- 未读取、写入或复制隔离的`backend/.local/test.db`。

## 服务器唯一性与发布前基线

- 核对时间：服务器UTC `2026-08-03T17:35:28Z`（北京时间2026-08-04 01:35）。
- 唯一目标：`39.97.255.232` / `iZ2ze7j78cztapjxez341xZ`；`/opt/zhiying-ai/app`与`/opt/zhiying-ai/backups`均存在。
- 排除候选：`8.138.244.218` / `iZ7xv7dvvqp46tlyepf6qsZ`；目标目录不存在，`zhiying_ai`容器数为0。
- 目标磁盘可用量：`154,504,772 KB`。
- `zhiying_ai`容器：5个；backend healthy，PostgreSQL/Redis healthy，worker/beat运行中；端口`18000`由该项目backend映射。
- Docker运行容器总数：5；非`zhiying_ai`容器数：0。
- 发布前容器基线SHA256：`b34f0ffec97945df545b3d6eef6ccee55fa9c1b1169bdd37d75e6231d913a3db`。
- 发布前非目标Docker容器基线SHA256：`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。
- 主机监听端口：46条；有序基线SHA256：`0eb873c9d90164fea98b0b463d887c37fbc7b820a83b431456668e3c65acd2cc`。
- 回环健康：HTTP成功，`{"status":"ok","service":"智营AI"}`。
- 公网首页、`/api/v1/health`、`/docs`：均HTTP 200。

## 下一门

只允许在`/opt/zhiying-ai/backups/TKT-AI-105-*`新建本票专属备份目录；先完成原代码归档、PostgreSQL逻辑备份、生产`.env`原位受限副本、SHA256及回滚静态校验。任一失败立即停止，原站继续运行。不得输出生产配置正文。
