# TKT-AI-107 发布前门禁

记录时间：2026-08-04 09:37 +08:00

## 当前决定

`APPROVE_BACKUP_GATE`

只读生产预检已通过。允许进入本票四层备份门；备份逐项验证通过前，不得上传候选、覆盖源码、构建或重建容器。

## 本地冻结输入

- 权威源：`frontend/src/views/content/TopicChatView.vue`
- 源码SHA256：`66958D96E3836361632F6C8A791001B77C65E9329E833ABF15AD889DE04223FE`
- 专项测试SHA256：`775168E2F39E37845EC731D5F540A73ABBE893A1C01D95174FB2EBAE6956B132`
- 本地生产构建入口SHA256：`38BD95B57C661D66A071E11117650A46FDD27BE7473E257B8D2334C9235FBE10`
- 目标页面构建文件：`TopicChatView-CH2fJ_08.js`
- 目标构建文件SHA256：`F71073E813A37B0FEBC446C4822D68387EEE09465AA43D29200F594F8A28C06D`

## 生产只读预检

- 目标：`39.97.255.232`，主机名`iZ2ze7j78cztapjxez341xZ`。
- 应用目录：`/opt/zhiying-ai/app`存在。
- Docker：运行容器总数5；`zhiying_ai`目标容器5；非目标Docker容器0。
- 目标服务：backend、worker、beat、PostgreSQL、Redis均运行；backend为healthy。
- 当前backend镜像ID：`sha256:564608094159429f4e8c91e220c9a1a1d3fba38252a8bb3f29249784e6132a27`。
- 目标容器累计重启：0。
- 磁盘可用：153,930,584 KB。
- 主机规范化监听：46项；SHA256=`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`，与TKT-AI-105正式发布后基线完全一致。
- 回环`/`、`/api/v1/health`、`/docs`：均HTTP 200。
- 预检未读取`.env`正文、未连接数据库执行查询、未修改服务器、未停止或重建容器。

## 下一门

仅允许在`/opt/zhiying-ai/backups/TKT-AI-107-*`创建本票专属备份目录，备份并验证：目标Vue源码、应用代码归档、受限生产`.env`副本、PostgreSQL自包含逻辑备份、当前backend镜像标签。任一失败立即停止，原站保持不变。
