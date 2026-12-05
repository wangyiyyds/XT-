# TKT-AI-104 前端本地用户测试候选

本目录是从冻结 `ai-content-marketing-platform/frontend` 生成的隔离 RC1 前端候选。它不是部署包，不包含凭据、真实账号、数据库、模型、计费、队列或平台授权。

当前候选包含 `TKT-AI-104-FE-R1`：登录密码显示/隐藏动作使用原生按钮，三宽热区为 44×44px，名称随“显示密码/隐藏密码”动态变化；登录提交、验证和API调用未改动。

## 候选边界

- 编译时 API 地址固定为 `http://127.0.0.1:8000/api/v1`，不会指向生产。
- 静态服务固定监听 `127.0.0.1:4173`，不对局域网或公网开放。
- `dist/` 是候选产物；既有 `frontend` 源码、依赖清单和锁文件始终只读。
- `.env.local.example` 只有无敏感信息的本地示例值，不应填写真实凭据。
- 本门只验证前端静态候选、公开/基础路由和响应式布局；后端认证、API、合成A/B数据、幂等、改稿及Script交接联调必须由后续 QA 使用隔离后端与合成fixture单独验证。

## 启动

在 PowerShell 中执行：

```powershell
Set-Location 'D:\商协会文档\ai-content-marketing-platform\local-test\TKT-AI-104\frontend'
$env:TEMP = Join-Path (Get-Location) 'runtime-temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
& 'D:\商协会文档\ai-content-marketing-platform\backend\.venv\Scripts\python.exe' -B .\serve_frontend.py
```

看到 `READY http://127.0.0.1:4173` 后打开：

- `http://127.0.0.1:4173/product`：无需认证的基础页面。
- `http://127.0.0.1:4173/auth/login`：登录入口；没有隔离后端时不要提交任何账号。

端口被占用时服务会直接失败，不会替换已有进程或自动换端口。

## 停止

在运行服务的 PowerShell 窗口按 `Ctrl+C`。停止后确认：

```powershell
Get-NetTCPConnection -State Listen -LocalPort 4173 -ErrorAction SilentlyContinue
```

无输出表示前端服务已停止。不要删除或清理 `runtime-temp/`；它不纳入交付manifest。

## 可复现构建

以下命令只读取冻结前端并把产物写入本票目录：

```powershell
Set-Location 'D:\商协会文档\ai-content-marketing-platform\frontend'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
$env:VITE_BASE_PATH = '/'
node .\node_modules\vite\bin\vite.js build --outDir 'D:\商协会文档\ai-content-marketing-platform\local-test\TKT-AI-104\frontend\dist' --emptyOutDir
```

该命令只重建本票锁定的 `dist/`，不清理源码、测试夹具或 `runtime-temp/`。

不运行会写入冻结前端目录的增量类型构建；本票复用此前已批准的冻结 RC1 类型/构建门，并对本次隔离产物单独做启动与响应式验证。

## 证据与清单

- `manifests/source-before.sha256` / `source-after.sha256`：本次构建输入前后哈希。
- `manifests/dist.sha256`：最终隔离构建产物逐文件哈希。
- `manifests/artifacts.sha256`：候选产物、说明、工具和证据哈希；排除自身、固定测试夹具、测试输出和 `runtime-temp/`。
- `BUILD_INFO.json`：构建工具、模块数、本地API基址与未联调边界。
- `evidence/frontend-responsive-measurements.json`：原始三宽测量。
- `evidence/frontend-375.png`、`frontend-390.png`、`frontend-428.png`：真实候选截图。
- `frontend/scripts/test-login-password-toggle.mjs`：R1专用语义、动态名称和44px边界检查。

## 不得宣称已通过

- 未连接或验证任何真实账号、认证、数据库、模型或真实平台。
- 未在本前端门完成后端健康、A/B隔离、任务创建、内容包、改稿、Script交接或弱网幂等联调。
- 未部署、上传或发布；用户测试只允许在项目经理批准的隔离后端与合成数据环境中继续。
