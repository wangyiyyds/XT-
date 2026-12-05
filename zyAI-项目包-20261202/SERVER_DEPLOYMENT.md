# 智营AI 旧服务器部署记录（历史配置）

> **注意：本文件记录的是旧服务器 `39.97.255.232` 的历史部署，不能作为当前新服务器已经完成的配置。**
> 当前唯一操作目标、更新方法和正式化步骤请先阅读 [CURRENT_DEPLOYMENT.md](./CURRENT_DEPLOYMENT.md)。

## 正式访问地址

- 程序地址：`https://ai.huixuanjia.com/`
- 健康检查：`https://ai.huixuanjia.com/api/v1/health`
- 接口文档：`https://ai.huixuanjia.com/docs`
- OpenAPI：`https://ai.huixuanjia.com/openapi.json`
- 服务器目录：`/opt/zhiying-ai/app`
- Compose 项目名：`zhiying_ai`
- 容器内部映射端口：`127.0.0.1:18000`

HTTP 会自动跳转到 HTTPS；旧入口 `/zhiying-ai/` 也会跳转到新域名。

## 隔离与现有服务保护

智营AI 使用独立 Docker 网络、数据卷、容器名和本机回环端口。Nginx 仅新增
`ai.huixuanjia.com` 专属虚拟主机，没有占用已有应用端口、MySQL 或原站点数据。

现有站点的默认 Nginx 配置保留，修改前备份位于：

- `/opt/zhiying-ai/backups/default.conf.before-zhiying-20260728-1607`
- `/opt/zhiying-ai/backups/default.conf.before-domain-20260729`

智营AI 域名配置：

- `/etc/nginx/conf.d/ai.huixuanjia.com.conf`
- 源文件：`deploy/nginx/ai.huixuanjia.com.conf`

## HTTPS 证书

- 证书：Let's Encrypt
- 域名：`ai.huixuanjia.com`
- 当前到期日：2026-10-26
- Certbot 自动续期已启用
- 自动续期演练已通过

手工复核：

```bash
certbot renew --cert-name ai.huixuanjia.com --dry-run
```

## 日常检查

```bash
cd /opt/zhiying-ai/app
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml ps
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml logs --tail=100 backend worker beat
curl -fsS https://ai.huixuanjia.com/api/v1/health
```

## 真实接口密钥

生产配置文件为 `/opt/zhiying-ai/app/.env`，权限应保持为仅 `root` 可读写。
字段、申请入口、平台 API 和回调地址见
[PLATFORM_API_ENDPOINTS.md](./PLATFORM_API_ENDPOINTS.md)。

阿里云短信、百炼、智能语音、OSS 和 Pexels 的生产密钥已经写入服务器，
不写入代码仓库。后续新增或轮换密钥后执行：

```bash
cd /opt/zhiying-ai/app
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml exec -T backend python -m app.cli.check_config --strict
docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml up -d --build
```

生产环境不会使用模拟短信、模拟 AI 或伪造的平台返回。密钥或平台权限缺失时，
对应能力会明确报告未配置，不会生成虚假结果。

## 已完成验证

- PostgreSQL、Redis、API、Celery Worker、Celery Beat 均正常运行。
- 阿里云短信已接通：使用专用 RAM 用户 `zhiying-sms`，仅授权 `dysms:SendSms`；
  签名 `惠选家镇江网络技术` 和模板 `SMS_498570067` 均为正常状态。
- 阿里云百炼已接通：生产模型为 `qwen-max`，真实文案调用返回成功。
- 阿里云智能语音已接通：项目 `智营AI生产语音` 使用语音合成试用服务；
  专用 RAM 用户 `zhiying-tts` 仅授权创建 NLS Token，真实测试已生成有效 MP3。
- 阿里云 OSS 已接通：私有 Bucket `zhiying-ai-media-1376109856353756`
  位于华北 2（北京），阻止公共访问已开启；专用 RAM 用户 `zhiying-oss`
  只具有该 Bucket 的对象读、写、删除权限。上传、下载、内容校验和测试对象清理均通过。
- Pexels 已接通：真实竖版素材检索及素材下载测试通过。
- 严格配置检查显示短信、AI 文案、语音合成、素材检索、对象存储、FFmpeg
  和完整视频链路均已就绪。
- 数据库迁移处于最新版本。
- 代理私有知识库已上线：资料按代理隔离，文本自动切片，创建选题时可多选，
  选题与文案生成区分“已选择、检索匹配、实际使用”。
- 知识库迁移版本为 `4a7d6e3c921b`；生产 CRUD、自动切片、可选状态和跨代理
  `404` 隔离检查均已通过，临时验证资料已清理。
- 定时发布和互动同步任务持续执行成功。
- HTTPS 首页、登录页和健康检查均可访问。
- 375/390/428px 移动端布局无横向溢出；390px 实机浏览器复核通过。
- HTTP 到 HTTPS 跳转、旧路径跳转、证书链和自动续期演练均通过。
- 原服务器首页、Nginx、MySQL 和已有程序均保持在线。
