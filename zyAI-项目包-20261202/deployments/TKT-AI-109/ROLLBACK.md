# TKT-AI-109 精确回滚方案

本文件冻结回滚顺序，不表示已执行。

1. 使用`/opt/zhiying-ai/backups/TKT-AI-109-20260804-131821/TopicChatView.vue.before`恢复唯一目标源码；调用`/usr/bin/cp -f`，不触发服务器`cp -i`别名。
2. 将`zhiying_ai-backend:tkt-ai-109-before-20260804-131821`重新标记为`zhiying_ai-backend:latest`。
3. 在`/opt/zhiying-ai/app`仅执行Compose项目`zhiying_ai`的`backend`服务强制重建，不使用`down`，不停止或重建postgres、redis、worker、beat。
4. 有界等待backend恢复healthy，并复核回环健康接口、5个目标容器、累计重启0、非backend四容器ID、46项监听和公网健康接口。
5. 本票没有数据库迁移或内容写入，默认不得恢复数据库dump；dump仅作为生产发布安全备份保留。
6. 任一源码、镜像、健康、容器隔离或监听门失败时停止，保留现场并升级用户。
