# 智营AI 外部平台接口与申请清单

更新日期：2026-07-29

这份清单对应当前生产程序。申请完成后，只需把下表中的凭证填入服务器
`/opt/zhiying-ai/app/.env`，不需要再修改业务代码。平台仍可能要求企业认证、
应用审核、短信签名/模板审核或内容发布权限审核。

## 一、需要申请的平台

| 平台 | 用途 | 申请入口 | 程序调用地址 | 需要填写 |
|---|---|---|---|---|
| 阿里云短信服务 | 登录/注册验证码 | `https://dysms.console.aliyun.com/` | `dysmsapi.aliyuncs.com`，API 版本 `2017-05-25`，动作 `SendSms` | `SMS_ACCESS_KEY`、`SMS_SECRET_KEY`、`SMS_SIGN_NAME`、`SMS_TEMPLATE_CODE` |
| 阿里云百炼/通义千问 | 选题、文案、脚本、互动建议 | `https://bailian.console.aliyun.com/` | `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` | `LLM_API_KEY`；模型默认 `qwen-max` |
| 火山方舟 Seedance 2.0 | AI 文生短视频 | `https://console.volcengine.com/ark/` | 创建：`https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks`；查询：同路径加 `/{task_id}` | `SEEDANCE_API_KEY`；模型默认 `doubao-seedance-2-0-260128` |
| Google Gemini Omni | AI 文生短视频（预览模型） | `https://aistudio.google.com/apikey` | `POST https://generativelanguage.googleapis.com/v1beta/interactions` | `GEMINI_API_KEY`；模型 `gemini-omni-flash-preview`，需付费层级及可用地区 |
| 阿里云百炼 HappyHorse | AI 文生有声短视频 | `https://bailian.console.aliyun.com/` | 创建：`https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis`；查询：`https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}` | `HAPPYHORSE_API_KEY`，留空时可复用 `LLM_API_KEY`；模型 `happyhorse-1.1-t2v` |
| 阿里云智能语音交互 | 文案转配音 | `https://nls-portal.console.aliyun.com/` | Token：`nls-meta.cn-shanghai.aliyuncs.com`；合成：`https://nls-gateway-cn-shanghai.aliyuncs.com/stream/v1/tts` | `TTS_ACCESS_KEY`、`TTS_SECRET_KEY`、`TTS_APP_KEY` |
| Pexels API | 视频竖版素材检索 | `https://www.pexels.com/api/` | `https://api.pexels.com/v1/search` | `STOCK_API_KEY` |
| 阿里云 OSS | 成片、封面和中间文件存储 | `https://oss.console.aliyun.com/` | `https://oss-cn-beijing.aliyuncs.com` | `OSS_ACCESS_KEY`、`OSS_SECRET_KEY`、`OSS_BUCKET`、`OSS_REGION` |
| 抖音开放平台 | 账号授权、视频发布、数据与互动 | `https://developer.open-douyin.com/` | OAuth：`https://open.douyin.com/platform/oauth/connect/`；Token：`https://open.douyin.com/oauth/access_token/`；上传：`https://open.douyin.com/api/douyin/v1/video/upload_video/`；发布：`https://open.douyin.com/api/douyin/v1/video/create_video/` | `DOUYIN_CLIENT_KEY`、`DOUYIN_CLIENT_SECRET` |
| 快手开放平台 | 账号授权、分片上传、视频发布、数据 | `https://open.kuaishou.com/` | OAuth：`https://open.kuaishou.com/oauth2/authorize`；Token：`https://open.kuaishou.com/oauth2/access_token`；开始上传：`https://open.kuaishou.com/openapi/photo/start_upload`；发布：`https://open.kuaishou.com/openapi/photo/publish` | `KUAISHOU_APP_ID`、`KUAISHOU_APP_SECRET` |
| 微信视频号 | 当前为人工发布交接 | `https://channels.weixin.qq.com/` | 当前不调用未获批的自动发布 API | 无；获得官方专属能力后再填微信参数 |

FFmpeg 已包含在 Docker 镜像内，不需要申请第三方接口。

当前已完成生产配置和真实调用验证的平台：

- 阿里云短信：专用 RAM 用户 `zhiying-sms`，仅具备 `dysms:SendSms` 权限；
  签名和验证码模板均已审核通过。
- 阿里云百炼：`qwen-max` 文案调用成功。
- 阿里云智能语音：专用 RAM 用户 `zhiying-tts`，项目 `智营AI生产语音`，
  真实测试已生成有效 MP3。
- 阿里云 OSS：专用 RAM 用户 `zhiying-oss`；私有 Bucket
  `zhiying-ai-media-1376109856353756` 位于华北 2（北京），上传、下载和删除测试通过。
- Pexels：素材检索与图片下载测试通过。

密钥只保存在服务器 `/opt/zhiying-ai/app/.env` 中，不写入本文档或代码仓库。

## 二、在平台后台登记的本系统地址

### 抖音

- 开放平台应用：`智营AI`（网站应用，应用 ID：`awkd2w5x7x4ykb9s`）
- 应用官网：`https://ai.huixuanjia.com/product`
- 授权回调：`https://ai.huixuanjia.com/api/v1/social-accounts/callback/douyin`
- Webhook：`https://ai.huixuanjia.com/api/v1/webhooks/douyin`

截至 2026-07-29，授权回调已经备案，Webhook 已通过抖音服务器的
challenge 实测并保存；应用基础资料与 JSBridge 安全域名已提交审核。
控制台预计 1～2 个工作日完成基础资料审核，审核前不会下发 Client Key
和 Client Secret。视频上传、发布、数据和互动接口只会在对应能力获批后启用，
不能仅凭密钥绕过平台能力审核。
- 建议申请权限：`user_info`、`video.create.bind`；数据、评论、私信能力按平台实际审核结果追加。

### 快手

- 授权回调：`https://ai.huixuanjia.com/api/v1/social-accounts/callback/kuaishou`
- Webhook：`https://ai.huixuanjia.com/api/v1/webhooks/kuaishou`
- 建议申请权限：`user_info`、`user_video_publish`、`user_video_info`。

### 微信视频号

- 预留 Webhook：`https://ai.huixuanjia.com/api/v1/webhooks/wechat`
- 目前 `WECHAT_PUBLISH_MODE=manual`。只有拿到微信官方明确下发的发布接口、
  AppID/Secret、上传路径和发布路径后，才切换为官方模式。

## 三、服务器中已预设、无需填写的地址

```dotenv
PUBLIC_BASE_URL=https://ai.huixuanjia.com
FRONTEND_ORIGINS=https://ai.huixuanjia.com

SMS_ENDPOINT=dysmsapi.aliyuncs.com
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
TTS_ENDPOINT=https://nls-gateway-cn-shanghai.aliyuncs.com/stream/v1/tts
STOCK_BASE_URL=https://api.pexels.com
OSS_ENDPOINT=https://oss-cn-beijing.aliyuncs.com
DOUYIN_API_BASE=https://open.douyin.com
KUAISHOU_API_BASE=https://open.kuaishou.com

SEEDANCE_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
SEEDANCE_MODEL=doubao-seedance-2-0-260128
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
GEMINI_VIDEO_MODEL=gemini-omni-flash-preview
HAPPYHORSE_BASE_URL=https://dashscope.aliyuncs.com/api/v1
HAPPYHORSE_MODEL=happyhorse-1.1-t2v
HAPPYHORSE_CNY_PER_SECOND=0.9

DOUYIN_REDIRECT_URI=https://ai.huixuanjia.com/api/v1/social-accounts/callback/douyin
KUAISHOU_REDIRECT_URI=https://ai.huixuanjia.com/api/v1/social-accounts/callback/kuaishou
```

## 四、AI 视频模型的费用保护

- 生成页不默认选择任何模型，必须由用户主动选择。
- 未配置、审核中或额度不足的模型不可点击，也不会提交请求。
- 付费模型先调用本系统 `POST /api/v1/video-tasks/quote` 获取服务端签名报价。
- 报价包含模型、画幅、时长、最小货币单位金额、币种、有效期和计费说明。
- 用户勾选确认后，创建任务必须携带 `quote_token`；过期、参数变化或服务端价格变化都会拒绝。
- Seedance 2.0 未核验账号真实单价前不签发付费报价；需在火山方舟控制台核验后填写
  `SEEDANCE_CNY_PER_SECOND`。
- HappyHorse 1.1 在华北 2（北京）的 720P 官方原价为 0.9 元/秒；优惠与实际扣费以百炼账单为准。
- Gemini Omni 按公开单价生成美元估算，实际金额以 Google 账单为准；程序不会自动重放结果未知的创建请求。

## 五、密钥填写后的验收顺序

1. 运行严格配置检查，确认没有缺少变量。
2. 用真实手机号收取一次短信验证码。
3. 生成一个选题和 15 秒测试脚本。
4. 合成一次配音，检索一张素材并生成测试视频。
5. 确认成片和封面已写入 OSS。
6. 分别完成抖音、快手账号授权。
7. 先发布测试/仅自己可见内容，再验证数据和互动同步。

平台接口能否调用不仅取决于密钥，还取决于应用状态和具体能力是否审核通过。
程序不会在权限未开通时伪造成功。
