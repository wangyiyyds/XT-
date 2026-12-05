# 智营AI（开发代号）

## 智销AI本地 Docker 部署

当前项目只按本机隔离环境部署。Docker 拉取镜像时建议在 PowerShell 中逐个执行，以便实时观察下载进度，避免多个基础镜像同时拉取：

```powershell
docker pull postgres:15-alpine
docker pull redis:7-alpine
docker pull node:22-alpine
docker pull python:3.12-slim
```

每条命令成功完成后再执行下一条。输出中的 `Already exists` 表示对应镜像层已缓存，不需要重新下载；`Downloading` 后的已下载大小持续增加表示拉取仍在正常进行，请不要中断。

四个镜像全部拉取成功后，在项目根目录执行本地部署脚本：

```powershell
cd D:\xtyx\code\智营AI\ai-content-marketing-platform
.\scripts\deploy-local-docker.ps1
```

本地服务只绑定 `127.0.0.1:8000`，使用本地测试配置，不连接生产环境或真实外部服务。

生产环境已部署至 `https://ai.huixuanjia.com/`。外部平台申请入口、接口地址和
本系统回调地址见 [PLATFORM_API_ENDPOINTS.md](./PLATFORM_API_ENDPOINTS.md)。

面向短视频营销代理商、MCN 和内容创作者的移动端 H5。当前代码已覆盖“认证 → AI 文案 → 视频生成 → 平台分发 → 评论/私信 → 数据看板”完整线路。

外部服务采用真实供应商适配器与能力开关：没有密钥或平台权限时会明确列出缺项并拒绝创建假任务；填好密钥、回调地址并取得对应资质后，无需再改业务代码。

## 直接访问

双击项目根目录的 `启动智营AI.cmd`，程序会打开：

`http://127.0.0.1:8000`

不再使用时双击 `停止智营AI.cmd`。本机直接运行默认使用 SQLite、控制台验证码和明确标记的 AI 演示模式，适合先查看页面和业务流程。

生产视频需要 TTS、素材服务、存储和 FFmpeg 同时就绪。Docker 镜像已包含 FFmpeg 与中文字体；本机直接运行时可通过 `FFMPEG_PATH` 指向已安装的 FFmpeg。

## 已实现能力

- 阿里云短信验证码与控制台开发模式。
- 通义千问结构化选题、流式文案、情感分析和回复建议。
- 代理私有知识库、文本/Markdown 资料喂养、相关片段检索，以及选题和文案上下文注入。
- 阿里云 TTS Token 获取与语音合成。
- Pexels 竖版素材检索、阿里云 OSS/本地媒体存储。
- FFmpeg 分镜合成、字幕烧录、旁白、可选 BGM、封面与真实任务进度。
- 视频生成前主动选择经典合成、Seedance 2.0、Gemini Omni 或 HappyHorse。
- 三家 AI 视频供应商的异步任务、结果转存、失败恢复和防重复扣费适配层。
- 服务端签名报价、有效期校验和用户付费确认；金额未知时禁止提交。
- Redis + Celery 视频 Worker、失败重试、定时发布和周期同步。
- 抖音 OAuth、视频上传/创建、数据、评论读取/回复和 Webhook 验签。
- 快手 OAuth、分片上传、发布、视频数据；评论接口按获批后下发路径启用。
- 视频号手动发布交接；取得专属官方发布能力后可切换官方适配器。
- 多账号加密 Token 存储、自动刷新、数据隔离。
- 评论收件箱、AI 回复建议、私信会话和按平台真实数据看板。
- PostgreSQL/SQLite、Alembic 增量迁移、Docker Compose 编排。

## 知识库使用

登录后从“我的 → 我的知识库”创建资料库，可以直接粘贴文字，也可以读取
`.txt` / `.md` 文件。每份资料保存后会自动拆成检索片段；创建选题时可选择
最多 10 个属于当前代理的知识库。

生成选题、继续对话或生成视频方案时，服务端都会按照本轮要求重新检索相关
片段，并向界面返回实际选中的知识库数和命中片段数。没有命中时不会伪造引用。
PDF、Word 暂未接入解析器，界面会明确提示，不会假装导入成功。

## 填写密钥

完整字段、申请位置、回调地址和验证方法见 [接口与部署配置说明](./接口与部署配置说明.md)。

复制 `.env.example` 为 `.env`，填写密钥和自己的 HTTPS 域名后运行配置检查：

```powershell
cd D:\商协会文档\ai-content-marketing-platform\backend
..\.venv\Scripts\python.exe -m app.cli.check_config --strict
```

检查程序只显示缺少的变量名，不会打印密钥内容。

## Docker 生产启动

安装 Docker 后，在项目根目录执行：

```powershell
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml up -d --build
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml ps
```

API 容器启动时自动执行 Alembic；Worker 负责视频和发布，Beat 负责到期发布与每 5 分钟互动/数据同步。默认访问端口为 `8000`，可用 `.env` 中的 `APP_PORT` 调整。

Dockerfile、Compose、依赖锁定和容器内健康检查已在 Alibaba Cloud Linux 3 服务器实机验证；PostgreSQL、Redis、API、Worker 与 Beat 均可正常启动。

## 本地验证

```powershell
cd D:\商协会文档\ai-content-marketing-platform
.\.venv\Scripts\python.exe -m pytest backend\tests -q
.\.venv\Scripts\python.exe -m ruff check backend\app backend\tests

cd frontend
pnpm run typecheck
pnpm run build
```

## 项目索引

- `frontend/`：Vue 3、Vant、ECharts、Pinia、Axios 和 Vite H5。
- `backend/`：FastAPI、SQLAlchemy、Alembic、Celery 和供应商适配器。
- `design/`：UI 设计师交付的设计系统、页面规范、交互原型和 Vue 交接文档。
- `PRODUCT.md`：产品事实与不可虚构边界。
- `DESIGN.md`：实现遵循的视觉和交互方向。
- `.env.example`：可复制的生产配置模板，不含真实密钥。
