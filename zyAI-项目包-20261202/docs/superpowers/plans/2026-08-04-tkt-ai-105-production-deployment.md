# TKT-AI-105 智营 RC1 正式站覆盖发布计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在保留 `https://ai.huixuanjia.com/` 现有入口的前提下，用已验收 RC1 覆盖现有智营正式站，并保证代码、数据库、配置均可恢复且服务器其他程序不受影响。

**Architecture:** 继续使用服务器现有 `/opt/zhiying-ai/app`、Compose 项目 `zhiying_ai`、回环端口 `127.0.0.1:18000`、专属 PostgreSQL/Redis/媒体卷和现有 Nginx 虚拟主机。发布采用“本地冻结包校验 → 服务器原站全备份 → 新镜像预构建 → 停止智营容器 → 原目录原子换位 → 原 Compose 项目重建 → 前后基线对比”的单站可回滚流程，不修改 Nginx、DNS、防火墙、其他站点或其他容器。

**Tech Stack:** Windows PowerShell、OpenSSH、Docker Compose、FastAPI、Alembic、PostgreSQL 15、Redis 7、Vue 3/Vite、SHA-256。

## Global Constraints

- 只执行 `TKT-AI-105`；`TKT-AI-104`、`backend`、`frontend`、`qa`、`design`冻结输入只读。
- 本地唯一写路径为 `ai-content-marketing-platform/deployments/TKT-AI-105/**` 与本计划文件。
- 服务器唯一写范围为 `/opt/zhiying-ai/app`、`/opt/zhiying-ai/backups/TKT-AI-105-*` 和 Compose 项目 `zhiying_ai`。
- 禁止读取或输出生产 `.env` 正文；只允许服务器原位受限复制和权限/哈希核对。
- 禁止把 `backend/.local/test.db`、任何 `.env`、缓存、虚拟环境、`node_modules`、本地 SQLite、合成账号或 QA 运行库打入发布包。
- 禁止调用短信、LLM、TTS、素材、计费或真实内容平台发布接口。
- 任一备份、回滚、磁盘、构建、迁移、健康或其他程序基线门失败时停止并保留原站运行。
- 当前工作区与智营目录不是 Git 仓库，不创建分支/worktree，不声称有提交隔离；使用目录锁、SHA 清单和单写者门禁。

---

### Task 1: 冻结发布身份、来源和服务器目标

**Files:**
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/PREFLIGHT.md`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/evidence/local-source-baseline.json`
- Modify: `Tickets.md`

**Interfaces:**
- Consumes: `TKT-AI-104`最终 QA 报告、根级 Docker/Compose 配置、两条已知 SSH 主机 `8.138.244.218` 与 `39.97.255.232`。
- Produces: 唯一服务器目标、发布前正式站/容器/端口/其他程序基线和是否允许进入备份门的结论。

- [ ] **Step 1: 核对本地冻结输入**

  重新计算 `local-test/TKT-AI-104/qa/final-manifest.json`、BE/FE/UI/FIXTURE 四份 manifest 和其声明文件的 SHA-256；要求全部匹配，且权威 `backend`/`frontend` 中被声明的冻结源码与 manifest 一致。

- [ ] **Step 2: 检查发布源排除项**

  对准备复制的文件列表反向检查：`.env`、`backend/.local`、`test.db`、`.venv`、`__pycache__`、`.pytest_cache`、`node_modules`、`dist`、`local-test`、`qa/runtime`、密钥/Token/密码命名文件命中数必须为 0。

- [ ] **Step 3: 唯一确认服务器身份**

  在安全登录身份可用后，对 `root@8.138.244.218` 和 `root@39.97.255.232` 只执行 `test -d /opt/zhiying-ai/app && docker ps --filter label=com.docker.compose.project=zhiying_ai --format '{{.ID}} {{.Names}} {{.Status}}'`。只有一个主机同时存在目标目录和 `zhiying_ai` 容器组时，记录为唯一目标；0个或2个匹配都停止。

- [ ] **Step 4: 记录不含敏感信息的发布前基线**

  记录目标主机名、UTC时间、磁盘可用量、`zhiying_ai`容器ID/镜像/状态/端口、全体容器名称/状态、监听端口列表，以及正式站首页和 `/api/v1/health` HTTP状态。不得执行 `docker inspect` 环境变量或 `docker compose config`。

- [ ] **Step 5: 决定首门**

  SHA、排除项、服务器唯一性、磁盘和现有健康全部通过才在 `PREFLIGHT.md` 写 `APPROVE_BACKUP_GATE`；否则写唯一失败原因并把 Ticket 置为 `Blocked`。

### Task 2: 生成并复验最小生产发布包

**Files:**
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/package/root/**`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/package/source-files.sha256`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/package/TKT-AI-105-RC1.zip`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/package/TKT-AI-105-RC1.zip.sha256`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/LOCAL_VERIFICATION.md`

**Interfaces:**
- Consumes: 权威根级 `Dockerfile`、`.dockerignore`、两份 Compose 文件及 `backend/**`、`frontend/**`。
- Produces: 不含凭据和本地运行数据的唯一 RC1 发布归档及逐文件哈希。

- [ ] **Step 1: 新鲜后端门**

  在专属临时工作目录和一次性 SQLite 路径运行后端全量 pytest、Ruff check、Ruff format check；显式设置测试数据库，禁止读取或写入 `backend/.local/test.db`。退出码必须全部为 0。

- [ ] **Step 2: 新鲜前端门**

  使用既有锁文件和本机已安装依赖运行所有已冻结专项脚本、`pnpm run typecheck` 和隔离输出目录的 `pnpm build`；不得下载/升级依赖或改锁文件。退出码必须全部为 0。

- [ ] **Step 3: 复制最小构建上下文**

  将根级 `Dockerfile`、`.dockerignore`、`docker-compose.yml`、`docker-compose.production.yml` 及完整 `backend`、`frontend` 复制到 `package/root`；复制时排除 Global Constraints 中全部禁止项。只保留 Docker 构建和运行所需源文件，不复制设计、QA证据、本地测试候选或历史产物。

- [ ] **Step 4: 生成清单和归档**

  对 `package/root` 中每个文件按相对路径排序计算 SHA-256 写入 `source-files.sha256`，再生成 `TKT-AI-105-RC1.zip` 和同名 SHA sidecar。

- [ ] **Step 5: 归档反向复验**

  在 `deployments/TKT-AI-105/verify-extract` 解压归档，逐项重算并要求与 `source-files.sha256` 100%一致；再次扫描排除项和凭据赋值模式，均为0才在 `LOCAL_VERIFICATION.md` 写 `APPROVE_UPLOAD_GATE`。

### Task 3: 备份原站并验证回滚材料

**Files:**
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/BACKUP_RECORD.md`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/evidence/server-backup-checksums.txt`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/ROLLBACK.md`

**Interfaces:**
- Consumes: 唯一目标主机、经复验发布包和正式站当前运行状态。
- Produces: 本票专属服务器备份目录、代码归档、PostgreSQL自定义格式备份、原位受限配置副本、回滚命令及 `APPROVE_DEPLOY_GATE`。

- [ ] **Step 1: 建立本票服务器备份目录**

  在 `/opt/zhiying-ai/backups` 下建立唯一 `TKT-AI-105-YYYYMMDD-HHMMSS` 目录并设为 `0700`；验证绝对路径前缀后再写入，禁止使用通配符删除或覆盖旧备份。

- [ ] **Step 2: 备份应用代码和受限配置**

  将 `/opt/zhiying-ai/app`（排除 `.env`）归档为 `app-code-before.tar.gz`；把 `.env` 仅在服务器原位复制为 `app.env.before`，保持 `0600`，只记录存在性、权限、字节数和SHA，不显示正文。

- [ ] **Step 3: 备份智营 PostgreSQL**

  通过现有 `zhiying_ai` PostgreSQL 容器执行 `pg_dump -U postgres -d content_platform -Fc`，输出到本票备份目录 `content_platform.before.dump`；要求命令退出0、文件非空，并用 `pg_restore --list` 成功读取目录。

- [ ] **Step 4: 校验回滚输入**

  对代码归档、配置副本、数据库备份和上传归档计算SHA；使用只读方式列出代码归档，确认根级 Compose/Dockerfile、backend、frontend均存在。任一失败不得停止现有容器。

- [ ] **Step 5: 写明可执行回滚顺序**

  `ROLLBACK.md`固定为：停止新`zhiying_ai`但不删卷 → 保留失败版本目录 → 把原应用目录换回 `/opt/zhiying-ai/app` → 如迁移已改变数据库则在智营 PostgreSQL 内重建 `content_platform` 并从 `content_platform.before.dump` 恢复 → 使用原 `.env` 和原 Compose 重建 → 复验健康与其他程序基线。不得把回滚描述成已执行。

- [ ] **Step 6: 决定部署门**

  所有备份和回滚输入通过后写 `APPROVE_DEPLOY_GATE`；否则 Ticket 改 `Blocked`，正式站保持原状。

### Task 4: 预构建并覆盖现有智营正式站

**Files:**
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/DEPLOY_RECORD.md`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/evidence/deploy-output.txt`

**Interfaces:**
- Consumes: `APPROVE_DEPLOY_GATE`、服务器备份目录、上传归档及原生产 `.env` 的原位副本。
- Produces: 使用 RC1 的 `zhiying_ai` 容器组，继续绑定 `127.0.0.1:18000`。

- [ ] **Step 1: 上传并验签**

  把唯一 ZIP 和 sidecar 上传到本票服务器备份目录；服务器重算 SHA 与本地 sidecar 必须一致。解压到该备份目录下 `next-app`，逐文件重算 `source-files.sha256` 必须全部一致。

- [ ] **Step 2: 复制生产配置但不读取正文**

  将 `app.env.before` 复制为 `next-app/.env` 并设 `0600`；只核对权限、字节数和SHA与原配置一致，不输出内容。

- [ ] **Step 3: 在不停止原站的情况下预构建镜像**

  从 `next-app` 使用项目名 `zhiying_ai` 和两份 Compose 文件执行 `docker compose build backend worker beat`。构建失败时删除动作禁止，原容器继续运行，Ticket 置为 `Blocked`。

- [ ] **Step 4: 确认切换前最后门**

  再次核对正式站健康、备份文件、镜像构建成功、端口18000当前只属于`zhiying_ai`、其他程序基线无异常；全部通过后才进入停机切换。

- [ ] **Step 5: 原子换位并重建**

  用原目录的两份 Compose 文件执行 `docker compose -p zhiying_ai down`，明确不带 `--volumes`；将 `/opt/zhiying-ai/app` 移到本票备份目录 `app.original`，再将 `next-app` 移到 `/opt/zhiying-ai/app`。随后用同一项目名和两份 Compose 文件执行 `docker compose up -d`。

- [ ] **Step 6: 等待迁移和健康结果**

  在有界时间内等待 PostgreSQL、Redis、backend健康；检查backend启动日志只取不含环境变量的迁移/错误行。任一容器反复重启、迁移失败或健康超时，立即按 `ROLLBACK.md` 恢复，不继续试错。

### Task 5: 正式站与其他程序发布后复验

**Files:**
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/POSTCHECK.md`
- Create: `ai-content-marketing-platform/deployments/TKT-AI-105/evidence/postcheck.json`
- Modify: `Tickets.md`

**Interfaces:**
- Consumes: 新`zhiying_ai`运行状态和发布前基线。
- Produces: 正式站可测试结论、其他程序不受影响证据及 Ticket 最终决定。

- [ ] **Step 1: 验证智营运行**

  检查`zhiying_ai`全部容器健康且无重启循环；服务器回环 `http://127.0.0.1:18000/api/v1/health`、公网首页、`/api/v1/health`、`/docs`均返回预期HTTP状态。

- [ ] **Step 2: 验证核心无副作用路径**

  只执行未登录访问、登录页静态资源、OpenAPI存在性和不触发外部服务的只读冒烟；不得发送短信、生成内容、调用付费模型、创建VideoTask或发布平台内容。

- [ ] **Step 3: 对比服务器其他程序**

  对比发布前后的非`zhiying_ai`容器名称/ID/状态、监听端口和已知站点HTTP状态；要求没有因本票停止、重启、端口漂移或健康下降。发现异常立即回滚智营并报告。

- [ ] **Step 4: 核对备份仍可用**

  再次验证本票代码归档、`.env`受限副本、数据库dump及其SHA仍存在且未改变；确认回滚命令引用的精确目录真实存在。

- [ ] **Step 5: 项目经理决定**

  全部门通过才将`TKT-AI-105`置为`Review`，保留发布锁直到用户完成正式站效果测试；若自动回滚成功则置为`Blocked`并记录唯一失败点，禁止声称已发布成功。

## Self-Review

- Spec coverage：覆盖用户“直接覆盖原站”及“不影响其他服务器程序”，包含独立发布票、备份、回滚、覆盖、健康和其他程序前后对比。
- Placeholder scan：命令目标、目录、Compose项目、端口、候选主机和失败条件均为具体值；动态时间戳由服务器生成且受固定前缀校验。
- Type/name consistency：全程仅使用 Ticket `TKT-AI-105`、锁`LOCK-AI-105-RELEASE`、Compose项目`zhiying_ai`、应用目录`/opt/zhiying-ai/app`和回环端口`18000`。
- Execution choice：用户已明确要求立即覆盖，按 Inline Execution 执行；不创建子代理。
