# TKT-AI-105 生产备份记录

- 目标：`39.97.255.232` / `iZ2ze7j78cztapjxez341xZ`
- 备份目录：`/opt/zhiying-ai/backups/TKT-AI-105-20260804-014702`
- 原代码归档：1,978,378字节，SHA256=`f19a117545f3cfc8be4b906b97ec9ad72836807afcc2e0fa43c3317b623b91fa`
- 生产配置受限副本：2,946字节，权限`600`，SHA256=`f0e2420651091680c3f472e5f1cec7f36108899620f471cfa6cd67a54aeac677`；未读取或记录正文。
- PostgreSQL自包含备份：134,929字节，权限`600`，SHA256=`7f3c56bedd0afba97a80c99194c6c92f61c4172b426e4504e4c42011207b95dd`；`pg_restore --list`共208条。
- 发布候选ZIP：487,775字节，161条目、反斜杠条目0，SHA256=`529c6a4a085c9b6a72ba893ef5035220cba2be852335658af627fd6db636e95a`。
- 部署前原站：Compose项目`zhiying_ai`共5个运行容器，backend healthy；回环及公网首页、health、docs均HTTP 200。

结论：代码、配置和数据库三层备份均已完成并通过非空、权限、哈希及可列举性检查，批准进入受控切换门。
