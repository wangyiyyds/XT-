# TKT-AI-107 生产备份记录

- 备份目录：`/opt/zhiying-ai/backups/TKT-AI-107-20260804-013927`
- 目标源码备份SHA256：`ab7834ab43506749438e9f5c8a2f9ae1e7b0da50dd2045faa3c7c0dca909d171`
- 应用代码归档SHA256：`2bf1d65ecb0d9451165cdcf4026814286b1d46cc5ea72f3c56995baf4b3c0bae`
- 生产配置受限副本：权限600，2946字节，SHA256=`f0e2420651091680c3f472e5f1cec7f36108899620f471cfa6cd67a54aeac677`；未读取或输出正文。
- PostgreSQL自包含dump：210756字节，可列举380项，SHA256=`e3244f9c101b896f6e2d8f577bf3247da1fe764da7b227070ddaeebc5c7b4ab5`。
- 原backend镜像ID：`sha256:564608094159429f4e8c91e220c9a1a1d3fba38252a8bb3f29249784e6132a27`
- 原backend备份标签：`zhiying_ai-backend:tkt-ai-107-before-20260804-013927`
- 原站基线：5个`zhiying_ai`容器、非目标Docker容器0、backend healthy、累计重启0、46项监听，监听SHA256=`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`。
- 备份门结论：全部非空、源码副本一致、代码归档可列举、配置权限正确、数据库dump可列举、备份镜像标签与原镜像ID一致；`APPROVE_DEPLOY_GATE`。
