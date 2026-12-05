# TKT-AI-107 正式站热修结果

状态：`Review`，等待用户本人点击“一键生成视频方案”执行付费链路验收。

## 已发布

- 生产源码SHA256：`66958d96e3836361632f6c8a791001b77c65e9329e833abf15ad889de04223fe`
- 新backend镜像ID：`sha256:ddf7e7f6988470398dedf6078ba60063f6c2899b28cb03a347c1aef352a895dc`
- 新backend容器ID：`084ac395ef81`
- 只以`--no-deps --force-recreate backend`替换backend；worker、beat、PostgreSQL、Redis容器ID未变化。

## 生产验证

- 5/5目标容器运行；非目标Docker容器0；backend healthy；累计重启0。
- 主机监听仍为46项，SHA256=`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`，与发布前一致。
- 近10分钟backend关键错误模式0。
- 回环与公网`/`、`/api/v1/health`、`/docs`均HTTP 200。
- 运行镜像内“一键生成视频方案”标签存在。
- 用户已登录的正式主题页刷新后，按钮`一键生成视频方案`计数1且可见；浏览器控制台错误0。

## 边界

未修改后端源码、数据库内容、生产配置、Nginx、DNS、防火墙、worker、beat、PostgreSQL、Redis、其他站点、其他容器或MySQL。未点击生产按钮，未调用付费模型、视频、TTS、短信或真实内容平台发布。曾因终端列宽截断镜像SHA末尾两位触发一次安全回滚，随后使用Docker返回的完整SHA重新发布并通过全部非付费门禁。
