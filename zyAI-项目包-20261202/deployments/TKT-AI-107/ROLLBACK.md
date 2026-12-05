# TKT-AI-107 精确回滚方案

本文件仅冻结回滚顺序，不表示已经执行。

实际冻结输入：备份目录`/opt/zhiying-ai/backups/TKT-AI-107-20260804-013927`；原源码SHA256=`ab7834ab43506749438e9f5c8a2f9ae1e7b0da50dd2045faa3c7c0dca909d171`；原backend镜像ID=`sha256:564608094159429f4e8c91e220c9a1a1d3fba38252a8bb3f29249784e6132a27`；备份标签=`zhiying_ai-backend:tkt-ai-107-before-20260804-013927`。恢复覆盖必须使用非交互式`cp`，避免服务器`cp -i`别名停在确认提示。

1. 发布前在本票专属`/opt/zhiying-ai/backups/TKT-AI-107-YYYYMMDD-HHMMSS`目录保存：目标Vue源码、PostgreSQL自包含dump、生产`.env`受限原位副本、当前backend镜像ID和独立备份标签；所有文件记录SHA256，`.env`正文不得读取或输出。
2. 只修改`/opt/zhiying-ai/app/frontend/src/views/content/TopicChatView.vue`，服务器复算必须等于本地冻结SHA256。
3. 只构建并替换Compose项目`zhiying_ai`的backend服务；不得停止、重建或修改postgres、redis、worker、beat，不得使用`down`或`--volumes`。
4. 新backend未在有界时间内健康、回环/公网失败、容器数/监听/其他程序基线漂移或日志出现关键错误时，立即把备份Vue恢复到应用目录，将备份backend镜像重新标记为Compose backend当前镜像，并以`--no-deps --force-recreate backend`恢复。
5. 回滚后复核5个`zhiying_ai`容器、backend健康、累计重启、回环/公网首页与health、未登录401、监听和其他程序基线。数据库未发生迁移或写入时不得恢复dump；dump仅作为上线安全备份保留。
6. 任一回滚输入、镜像、哈希或健康门失败时停止继续变更，保留现场并升级用户。

发布过程中曾因Workbench 97列显示截断了构建镜像SHA末尾两位，校验器把完整镜像`...a895dc`误写成`...a895`并触发一次安全回滚；原源码和原镜像恢复后健康200。随后以Docker `image inspect`返回的完整SHA重新切换并通过全部门禁。该事件未修改数据库、未触碰其他四个容器或其他服务器程序。
