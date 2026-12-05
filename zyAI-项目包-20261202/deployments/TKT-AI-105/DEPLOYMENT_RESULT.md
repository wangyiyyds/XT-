# TKT-AI-105 正式站发布结果

结论：`APPROVE`。RC1已受控覆盖现有智营正式站，正式入口为 <https://ai.huixuanjia.com/>。

## 发布结果

- 唯一目标：`39.97.255.232` / `iZ2ze7j78cztapjxez341xZ`。
- 应用目录：`/opt/zhiying-ai/app`；旧版保留在本票备份目录的`app.original`。
- Compose项目：`zhiying_ai`，5/5容器运行；backend healthy；累计重启0。
- 数据库迁移：`4a7d6e3c921b` → `8f2c1a9d4b7e (head)`。
- 当前应用161个生产文件逐项SHA256复核通过；生产配置权限`600`且哈希与受限备份一致，未读取或记录正文。

## 验收证据

- 回环首页、`/api/v1/health`、`/docs`：HTTP 200。
- 正式域名首页、`/api/v1/health`、`/docs`：HTTP 200。
- 明确认证接口`/api/v1/auth/me`：回环及正式域名均HTTP 401。
- backend/worker/beat近20分钟关键错误模式：0。
- 发布后服务器运行容器总数仍为5，全部属于`zhiying_ai`。
- 发布前后规范化监听端口均为46项，SHA256均为`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`。
- Chrome页面烟雾测试：正式登录页正常渲染，手机号、密码、登录、注册、用户协议和隐私政策入口均可见。

## 边界

未修改Nginx、DNS、防火墙、其他站点、其他容器、MySQL或服务器其他程序；未调用付费模型、短信、TTS或真实内容平台发布。回滚未触发，代码、数据库和配置备份继续保留。
