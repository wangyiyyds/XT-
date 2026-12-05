# TKT-AI-104-BE 本地后端候选

本目录是冻结后端的隔离本地测试候选。它只绑定 `127.0.0.1`，数据库、媒体、日志和进程状态全部写入本目录的 `.local/`；不使用权威后端的 `.local`，不连接 PostgreSQL、生产、Redis/Celery、真实认证或外部模型。

## 前置条件

- Windows PowerShell 5.1 或 PowerShell 7。
- 默认复用冻结后端已经验收的 `.venv` Python；也可通过 `-PythonExecutable` 指定已安装锁定依赖的 Python。
- 不需要生产密钥、Token、Cookie、平台账号或第三方凭据。

## 完整性检查

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Verify-Candidate.ps1
```

检查会同时验证冻结源、候选副本和不可变候选文件；任何缺失或漂移都会失败。

## 启动与停止

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Backend.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Stop-Backend.ps1
```

默认地址为 `http://127.0.0.1:18081`，健康接口为 `GET /api/v1/health`。若端口占用，可为启动和冒烟同时传入相同的 `-Port`。启动时先把 Alembic 迁移应用到 `.local/tkt-ai-104.db`，随后启动候选副本；不会写冻结源码目录。

## 一键冒烟与重放

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Smoke-Test.ps1
```

冒烟实际验证健康接口、OpenAPI中的冻结脚本交接路由、未登录访问返回401，并在 `finally` 中停止服务。结果写入 `evidence/smoke-result.json`，最后确认端口已关闭。重复执行使用同一候选SQLite并重复应用幂等迁移。

## 隔离与恢复

- 运行数据：`.local/tkt-ai-104.db`
- 日志：`.local/logs/`
- 进程状态：`.local/backend-process.json`，正常停止后删除
- 冒烟证据：`evidence/smoke-result.json`

若启动异常，先运行 `Stop-Backend.ps1`。只有进程根路径和Python可执行文件均与候选记录匹配时停止脚本才会终止进程。不要把本候选切换到生产环境，不要填入真实凭据，也不要执行发布、计费、VideoTask或外部模型操作。

