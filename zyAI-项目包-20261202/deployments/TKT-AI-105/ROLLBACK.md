# TKT-AI-105 回滚方案

1. 仅停止Compose项目`zhiying_ai`，不得使用`--volumes`，不得操作其他容器。
2. 将失败的新应用目录保留到本票备份目录，将`app.original`原子移回`/opt/zhiying-ai/app`。
3. 使用原Compose配置重新启动`zhiying_ai`，等待5个容器稳定并复核backend健康、回环及公网首页/health/docs。
4. 仅当新版本实际执行数据库迁移且旧版本无法在现有架构运行时，才从`content_platform.before.dump`恢复；恢复前再次确认目标为智营PostgreSQL，不操作MySQL或其他数据库。
5. 任一步失败即停止继续变更，保留现场并升级用户。

本方案已完成静态路径、备份文件、哈希和启动命令校验；截至记录时尚未触发回滚。
