# 当前部署唯一事实源

> 更新日期：2026-08-21（Asia/Shanghai）；最后实测更新：2026-11-13（核对线上地址 `git.xiantingedu.com`）
> 本文件是后续部署询问的首要依据。除非用户明确修改本文件所述目标，否则不得把旧服务器或旧部署记录重新当作操作目标。

## 1. 唯一操作目标

- 新服务器公网 IP：`39.105.164.244`
- 主机名：`iZ2ze97rc79n5gby9xzzy1Z`
- 应用目录：`/opt/zhiying-ai/app`
- 当前测试入口：`http://39.105.164.244:18000`（仅内网/测试，公网不通）
- 目标正式域名：`https://git.xiantingedu.com`（前端入口 `/workspace`，后端 `/api/v1`）
- 登录页：`https://git.xiantingedu.com/workspace/auth/login`
- 健康接口：`https://git.xiantingedu.com/api/v1/health`
- 登录页和健康接口：已实测返回正常（2026-11-13 实测，后端 `{"status":"ok","service":"先霆招生获客系统"}`）

旧服务器 `39.97.255.232` 仅保留为历史记录，不再作为检查、上传、更新、DNS、Nginx、证书或回滚操作目标。

旧域名 `ai.huixuanjia.com`（解析到 `60.205.247.93`，旧惠选家域名）实测返回 502，疑似已下线/旧版，**不再作为操作目标**。当前线上系统已迁移至 `git.xiantingedu.com`。

## 2. 当前服务器运行事实

- Compose 项目：`zhiying_ai_staging`
- Compose 文件：`/opt/zhiying-ai/app/docker-compose.local.yml`
- 服务器专用环境文件：`/opt/zhiying-ai/app/.env.local.docker`
- Backend 镜像：`zhixiao-ai-local:latest`
- 当前服务：`backend`、`postgres`、`redis`
- 任务模式：`TASK_MODE=inline`
- 当前没有独立 `worker`、`beat`
- Backend 容器端口映射：`127.0.0.1:18000 -> 8000`
- 公网仅开放 `80/443`，由 nginx 按路径分流：`/workspace` 给前端 SPA，`/api/v1` 给后端；后端 `18000` 仅监听内网，公网不可直连
- 服务器原有 `mysql8` 不属于本项目，任何部署不得修改或重启它
- 最近一次实测数据库迁移：`a6b8d2f4c913 (head)`

当前服务器属于同一台新服务器的“测试运行阶段”。后续配置 Nginx、DNS 和 HTTPS 是这套部署的正式化步骤，不是另一台服务器或另一套部署。

## 3. 当前待部署代码

- 最近核对的本地分支：`main`
- 最近核对时与 `origin/main` 一致
- 最近冻结提交：`06c1fef8a053c2d95e29c6ccd3fa50161f0c0df9`
- 对应 Alembic head：`d4b7a1e9c263`
- 发布包：`D:\zyAI\.artifacts\releases\zhiying-ai-06c1fef8a053-20260821.tar.gz`
- 发布包 SHA256：`836a9c2db046408b3a7704a840fac04035a103a8a45bb9dec8ecad0036accdf9`

以后部署前必须重新读取 `git rev-parse HEAD` 和 `alembic heads`。如果代码继续更新，应生成新的版本化压缩包，并在本节追加新的冻结记录，不得继续把上述提交误称为最新版本。

## 4. 唯一认可的测试环境更新方式

使用“本地冻结版本包 → 上传服务器 → 校验 → 候选目录解压 → 恢复服务器专用配置 → 仅重建 Backend → 验证”的流程。

### 必须保留

- 服务器现有 `.env.local.docker`
- 服务器现有 `docker-compose.local.yml`
- Compose 项目名 `zhiying_ai_staging`
- PostgreSQL、Redis 现有数据卷
- 媒体和视频任务数据卷
- 服务器原有 `mysql8`

发布包中的同名 `docker-compose.local.yml` 不得直接覆盖服务器专用版本。发布包不得包含或上传本机 `.env.local.docker`。

### 发布前备份

每次更新必须先备份：

1. `/opt/zhiying-ai/app` 当前代码；
2. `.env.local.docker` 和服务器专用 `docker-compose.local.yml`；
3. PostgreSQL `content_platform` 数据库；
4. 当前 Backend 镜像 ID，并为旧镜像增加版本化回滚标签。

### 固定构建和更新命令

进入已恢复服务器专用配置的新应用目录后执行：

```bash
cd /opt/zhiying-ai/app

docker compose \
  --project-name zhiying_ai_staging \
  --env-file .env.local.docker \
  -f docker-compose.local.yml \
  config --quiet

docker compose \
  --project-name zhiying_ai_staging \
  --env-file .env.local.docker \
  -f docker-compose.local.yml \
  build backend

docker compose \
  --project-name zhiying_ai_staging \
  --env-file .env.local.docker \
  -f docker-compose.local.yml \
  up -d --no-deps --force-recreate backend
```

Backend 启动时由 `backend/docker-entrypoint.sh` 自动执行 `python -m alembic upgrade head`。测试环境更新不停止、不删除、不重建 PostgreSQL 和 Redis，也不创建独立 Worker/Beat。

### 固定验证命令

```bash
cd /opt/zhiying-ai/app

docker compose \
  --project-name zhiying_ai_staging \
  --env-file .env.local.docker \
  -f docker-compose.local.yml \
  ps

docker compose \
  --project-name zhiying_ai_staging \
  --env-file .env.local.docker \
  -f docker-compose.local.yml \
  exec -T backend python -m alembic current

curl -fsS http://127.0.0.1:18000/api/v1/health
```

验收要求：

- Backend 为 `healthy`，累计重启为 0；
- PostgreSQL、Redis 保持原容器和原数据卷；
- Alembic 版本等于本次发布代码的实际 head；
- 回环健康接口返回 HTTP 200；
- 当前测试入口登录页和健康接口返回 HTTP 200；
- 新增接口和页面资源确实来自本次冻结版本。

## 5. 同一服务器的正式化步骤（已完成）

> 状态：本节的正式化步骤**已完成**。系统已以 `https://git.xiantingedu.com` 正式上线（前端 `/workspace`、后端 `/api/v1`，nginx 按路径分流，公网仅 `80/443`）。以下条目保留为历史操作记录。

测试版本更新并验证后，继续在 `39.105.164.244` 完成：

1. 配置并严格检查生产环境变量；
2. 安装和配置 Nginx，反向代理至 `127.0.0.1:18000`；
3. 在阿里云把 `ai.huixuanjia.com` 的 A 记录切换到 `39.105.164.244`；
4. 在新服务器重新申请 `ai.huixuanjia.com` HTTPS 证书；
5. 验证 `https://ai.huixuanjia.com/auth/login` 和健康接口；
6. 验证成功后关闭公网 `18000`，安全组只开放需要的 `80/443`；
7. 检查第三方服务是否配置了旧服务器出口 IP 白名单。

仓库现有 `SERVER_DEPLOYMENT.md`、旧 Nginx 文件、旧证书路径和旧服务器备份只能作为历史参考，不能证明新服务器已经完成上述正式化步骤。

## 6. 后续询问和记录规则

处理任何部署问题时按以下顺序：

1. 先读本文件；
2. 操作目标固定为 `39.105.164.244`；
3. 再核对服务器实时容器、镜像和 Alembic 版本；
4. 再核对本地 `HEAD`、测试结果和 Alembic head；
5. 只使用本节规定的 staging 更新命令，除非用户明确批准改变架构；
6. 每次发布后在本文件追加时间、提交、包哈希、镜像 ID、容器 ID、迁移版本和健康结果。

粘贴在对话中的远程终端输出可以作为事实证据，但不代表远程终端已经连接给 Codex。没有可控 Workbench 标签页或 SSH 授权时，可以完成本地打包和命令准备，但不能宣称已经上传或部署。
