# TKT-AI-107 R1 快捷入口首屏修订发布结果

- 时间：2026-08-04（Asia/Shanghai）
- 决定：APPROVE（非付费生产门通过；付费模型链路仍待用户本人点击验收）
- 变更：仅将`TopicChatView.vue`的“生成视频方案”快捷项从第4项调整为第1项；接口、发送逻辑、样式、数据库与配置均未改变。

## 本地验证

- 专项测试先红后绿；最终4/4通过。
- 全部`frontend/scripts/test-*.mjs`通过。
- `npm.cmd run typecheck`通过。
- `npm.cmd run build`通过，998 modules transformed；`dist`共60个文件。
- 源码SHA256：`f5daa60e430405fa087f0918aa1efa5e39b949cb25a94efc663e2d7e18c4ba60`。
- 专项测试SHA256：`03894758377d7f76846e015d50d09ed380c740eaa147163dea9510ee8e3fc693`。
- `dist/index.html` SHA256：`0067faf67e6147390f4d716361f3e74fbf39aa7af8bf076c4b7dcc658555f5c3`。
- 目标构建文件`TopicChatView-bLEk-4Pb.js` SHA256：`0f46be07ce0b0cdef4a885f681690691d2dfc01439b86b0027f813778500ee8b`。

## 备份与回滚

- 增量备份目录：`/opt/zhiying-ai/backups/TKT-AI-107-R1-20260804-102304`。
- 变更前源码SHA256：`66958d96e3836361632f6c8a791001b77c65e9329e833abf15ad889de04223fe`。
- 变更前镜像：`sha256:ddf7e7f6988470398dedf6078ba60063f6c2899b28cb03a347c1aef352a895dc`。
- 回滚镜像标签：`zhiying_ai-backend:tkt-ai-107-r1-before-20260804-102304`。
- 完整数据库、配置与首版源码/镜像备份仍保留于原TKT-AI-107备份目录；本轮未修改数据库或配置。
- 回滚方式：恢复本轮`TopicChatView.vue.before`，把上述回滚镜像重新标记为`zhiying_ai-backend:latest`，再仅重建`zhiying_ai`项目的`backend`服务。

## 生产结果

- 新backend容器：`ab84e4be716e`。
- 新镜像：`sha256:987751eb437d69d202816bab13c1e8d660aa731f54b7bc57a2b1fe679a37a72d`。
- backend健康；服务器运行容器5个，均属于`zhiying_ai`；累计重启0。
- 其余4个容器ID未变。
- 监听项46个，SHA256=`a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7`，与发布前一致。
- 新源码SHA256与本地一致；容器构建物内快捷项顺序验证PASS。
- 近10分钟关键错误模式0。
- 回环与公网`/`、`/api/v1/health`、`/docs`均HTTP 200。
- 正式页379px视口复验：按钮文本为“一键生成视频方案”，位于快捷栏第1项，边界`x=16`、`y=782`、`width=120`、`height=34`，完整处于视口内。

## 受控异常记录

- 第一次候选检查因人工抄录镜像SHA遗漏末尾2字符而在切换前停止；未改变线上容器。
- 一次Compose切换遗漏项目名，Docker创建了`app-backend-1`（Created状态）、`app_default`空网络及4个同时间创建的空卷；端口冲突阻止其启动，原5个`zhiying_ai`容器保持运行。项目归属、状态和网络连接数核对后，已精确移除这些临时对象；最终复验`TEMP_ARTIFACTS=0`。
- 随后使用明确项目名`zhiying_ai`重建并切换唯一backend，全部生产门通过。

## 未执行项

- 未点击“一键生成视频方案”，因为该动作会实际调用既有付费模型；需用户本人完成行动时验收。
- 未调用视频、TTS、短信或真实内容平台发布；未修改PostgreSQL、Redis、Nginx、DNS、防火墙、其他站点或服务器其他程序。
