# TKT-AI-109 发布前基线

- 时间：2026-08-04（Asia/Shanghai）
- 主机：`iZ2ze7j78cztapjxez341xZ`
- 应用目录：`/opt/zhiying-ai/app`
- 目标源码：`frontend/src/views/content/TopicChatView.vue`
- 变更前源码SHA256：`f5daa60e430405fa087f0918aa1efa5e39b949cb25a94efc663e2d7e18c4ba60`
- Compose项目：`zhiying_ai`
- 运行容器：5个，全部属于目标项目；backend为healthy，累计重启0。
- 监听基线：46项，SHA256=`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`。
- 发布前回环与公网健康接口均为HTTP 200。
- 范围结论：只允许替换目标Vue源码并重建`backend`服务；禁止修改后端源码、数据库内容、Nginx、DNS、防火墙、postgres、redis、worker、beat或其他服务器程序。

结论：`APPROVE_DEPLOY_GATE`。
