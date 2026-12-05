# Vue3 + Vant 实现交接

## 1. 技术边界

- Vue 3.4+、Vue Router 4、Pinia、Vant 4、Axios、EventSource、ECharts。
- 设计稿只定义界面与交互，不代表 API、OAuth、支付或平台能力已经开通。
- 375px、390px、414px、428px 四个宽度至少各验收一次。

## 2. Vant 组件映射

| 设计组件 | Vant 基础 | 说明 |
|---|---|---|
| 顶部栏 | `NavBar` | 微信内置浏览器避免双返回 |
| 底部 Tab | `Tabbar` / `TabbarItem` | 4 项固定，支持安全区 |
| 表单 | `Form` / `Field` | 错误信息跟随字段 |
| 主按钮 | `Button` | `loading` 与 `disabled` 分开 |
| 筛选标签 | `Tabs` / `Tag` | 选中同时有文字/图标变化 |
| 底部面板 | `Popup position="bottom"` | `Teleport` 到 body，避免裁切 |
| 操作确认 | `ActionSheet` | 优先于居中弹窗 |
| 危险确认 | `Dialog` | 仅重置、解绑、放弃修改使用 |
| 时间选择 | `DatePicker` + `TimePicker` | 组合校验平台规则 |
| 下拉刷新 | `PullRefresh` | Tab 根页使用 |
| 长列表 | `List` | 分页与空状态分离 |
| 骨架 | `Skeleton` | 按真实结构定制 |
| 图片/视频 | `Image` / 原生 `video` | 9:16 比例；失败有替代 |
| 通知 | `Notify` / `Toast` | Toast 不承载长错误 |
| 上传 | `Uploader` | 封面/头像；压缩与进度 |
| 模型单选 | `RadioGroup` + `Cell` | 自定义 `ZyModelOption` 外观；不可用原因常驻 |
| 参数选择 | `Picker` / `Field` | 选项完全来自所选模型能力 |
| 费用确认 | `Popup position="bottom"` + `Checkbox` | 二次确认；费用字段不完整时主按钮禁用 |

`ProductionRoute`、`TaskRow`、`GenerationProgress`、`PermissionGate`、`AIReplySuggestions`、`ZyModelOption`、`ZyCostQuote` 为业务组件，不能只用 Vant 默认样式拼装。

## 3. CSS 变量建议

```css
:root {
  --zy-color-brand: #087d77;
  --zy-color-brand-press: #066a65;
  --zy-color-brand-soft: #e5f3f1;
  --zy-color-ink: #102638;
  --zy-color-text: #334b5d;
  --zy-color-muted: #5f7483;
  --zy-color-bg: #f3f6f8;
  --zy-color-surface: #ffffff;
  --zy-color-line: #d8e2e7;
  --zy-color-success: #217653;
  --zy-color-warning: #a65f08;
  --zy-color-danger: #c53f47;
  --zy-radius-sm: 10px;
  --zy-radius-md: 14px;
  --zy-radius-lg: 18px;
  --zy-space-page: 16px;
  --zy-tabbar-height: 58px;
  --van-primary-color: var(--zy-color-brand);
  --van-background: var(--zy-color-bg);
  --van-text-color: var(--zy-color-ink);
  --van-text-color-2: var(--zy-color-muted);
  --van-border-color: var(--zy-color-line);
  --van-radius-md: var(--zy-radius-sm);
}

@media (min-width: 414px) {
  :root { --zy-space-page: 20px; }
}
```

## 4. 建议组件接口

```ts
type Stage = "topic" | "script" | "video" | "publish" | "interaction"
type StageState = "completed" | "current" | "waiting" | "blocked" | "skipped"

interface RouteStage {
  key: Stage
  label: string
  state: StageState
  statusText: string
}

interface PermissionState {
  capability: string
  status: "available" | "unbound" | "expired" | "unsupported" | "plan_limited"
  reason?: string
  actionLabel?: string
}

type VideoModelState =
  | "unconfigured"
  | "available"
  | "preview_review"
  | "quota_insufficient"

interface VideoModelCatalogItem {
  id: string
  code: "classic" | "seedance_2" | "gemini_omni" | "happyhorse" | string
  display_name: string
  state: VideoModelState
  state_reason?: string
  duration_options: number[] | null
  ratio_options: string[] | null
  audio_capabilities: Array<"generate" | "preserve" | "unsupported"> | null
  quota_remaining?: number | null
}

interface VideoCostQuote {
  quote_token: string
  model_id: string
  amount_minor: number | null
  currency: string | null
  billing_note: string | null
  expires_at: string | null
  account_balance_minor?: number | null
}
```

关键规则：

- 前端可识别的模型目录候选为“经典合成（现有 TTS + 素材 + FFmpeg）”“Seedance 2.0”“Gemini Omni”“HappyHorse”，这些名称只是目录项，不得据此写死可用性、供应商能力、价格或优先级；实际渲染以服务端目录为准。
- 路线状态来自服务端任务，不由前端根据页面停留位置猜测。
- 视频百分比来自任务接口；前端只做平滑插值，不自行累计。
- 平台能力同时读取 `bound_status`、`token_status`、`capabilities` 和业务开关。
- 金额、套餐、用量与指标缺失时返回 `null` 并显示 `—`，不要把 `null` 转成 0。
- 模型列表、状态与能力每次进入页面重新校验；前端候选名称不得推导为“已接通”。
- 参数必须属于服务端返回的 `duration_options`、`ratio_options` 和 `audio_capabilities`；空数组与 `null` 分别表达“不支持”和“能力未知”。
- 费用仅使用服务端整数最小货币单位格式化。`amount_minor === null` 显示“费用暂不可估算”，并禁止付费提交。
- 付费提交必须回传 `quote_token`；报价过期、额度变化或模型状态改变时返回模型页重验，不能静默改价。
- `RadioGroup` 只注册 `state === "available"` 的选项；其他模型同时设置 `disabled` 与 `aria-disabled="true"`，初始无默认选中项。
- 自定义单选卡按 DOM 顺序支持方向键移动，使用 roving `tabindex` 保证仅一个可用选项进入 Tab 顺序。
- 费用确认使用真实 `Checkbox`。报价、报价令牌、余额校验齐全且用户主动勾选后，才启用“确认付费并生成”。

### 4.1 模型选择状态机

界面需覆盖五类可独立测试的状态：

| 界面状态 | 数据依据 | 选择与提交 |
|---|---|---|
| 未配置 | `state === "unconfigured"` | 不可选；显示服务端原因 |
| 可用 | `state === "available"` | 可单选；继续校验动态参数与报价 |
| 预览/审核中 | `state === "preview_review"` | 不可选；可展示审核说明 |
| 额度不足 | `state === "quota_insufficient"` | 不可创建任务；购买/补充入口受服务端业务开关控制 |
| 付费确认 | 已取得完整、未过期的服务端报价 | 打开二次确认；不是目录项的静态可用状态 |

建议页面状态初始值为 `selectedModelId = null`，不可根据数组首项或本地偏好自动选中。模型目录刷新、报价过期、额度变化或状态改变后，需要重新校验所选项；若不再满足 `state === "available"`，清除可提交状态并显示服务端原因。

时长、比例和音频控件按所选目录项动态生成。`duration_options`、`ratio_options`、`audio_capabilities` 为 `null` 时显示“能力待确认”并禁用继续；空数组表示该能力不支持，不得回退到前端默认值。

### 4.2 报价与二次确认

- `amount_minor`、`account_balance_minor` 等金额字段是服务端整数最小货币单位，显示时必须结合 `currency` 统一格式化；前端不得使用浮点数重新计算费用。
- `amount_minor === null`、币种缺失、`quote_token` 缺失或报价仍在请求时，显示“费用暂不可估算”，并禁用付费提交。
- 第一步主按钮为“确认模型与参数”；取得完整报价后再用 `Popup position="bottom"` 打开“确认本次生成费用”。
- 面板内使用真实、默认未勾选的 `Checkbox`。模型、参数摘要、费用、余额/额度、计费说明、有效期齐全且用户主动勾选后，才启用“确认付费并生成”。
- 创建任务时原样提交 `quote_token`。服务端返回报价过期、额度变化或模型状态改变时，关闭确认面板、保留已选参数、重新拉取报价，并要求用户再次勾选确认；不得静默改价或沿用旧令牌。

### 4.3 模型页响应式验收

- 375px：模型卡单列；名称、状态与原因完整可读；参数摘要允许单列；主次按钮可上下排列。
- 390px：设计基准；模型卡单列，参数摘要优先两列，底部操作避开安全区。
- 414px、428px：增加页面左右边距至 20px，可展示更长的能力与计费说明，但不改变信息层级或放大标题。
- 四种宽度均不得横向滚动；单选卡、真实复选框和按钮触控区域不小于 44px；二次确认面板必须能滚动看到报价有效期、禁用原因与全部动作。

## 5. SSE 对话

- 使用可取消的 EventSource 封装或 fetch-stream。
- `chunk` 直接追加；`script` 保存结构化方案；`done` 结束状态。
- 页面离开前确认是否继续后台生成；如后端支持任务化，记录任务 ID 后允许离开。
- 断线保留已有 chunk，并展示“继续生成”，不得清空整段内容。
- 对话历史最多展示最近 20 轮；更早记录按产品规则折叠或分页。

## 6. 安全区与键盘

```css
.app-bottom-safe {
  padding-bottom: calc(var(--zy-tabbar-height) + env(safe-area-inset-bottom));
}

.bottom-action {
  padding-bottom: max(12px, env(safe-area-inset-bottom));
}
```

- 使用 `visualViewport` 监听软键盘高度；键盘出现时隐藏 Tabbar。
- 输入区不可被 `position: fixed` 的操作栏遮挡。
- 微信浏览器返回时，如果编辑未保存，走统一路由守卫。

## 7. 图表

- ECharts 按需引入 line/bar 模块。
- 数据为空时不初始化图表实例，渲染设计空状态。
- 图表 tooltip 支持触摸；不依赖 hover。
- 数值使用后端格式化单位或前端统一 formatter，保持原始值可访问。
- 平台对比可用平台色；总览趋势使用信号青。

## 8. 可访问性

- 自定义站点节点、任务行和底部导航提供 `aria-label`。
- 图标按钮必须有文字替代。
- 焦点样式使用 `2px solid #087D77` + 2px offset。
- 颜色状态同时提供图标和文本。
- 动效遵守 `prefers-reduced-motion`。
- 拖拽排序必须提供“上移/下移”按钮。

## 9. 性能

- 首屏仅加载工作台必需接口；图表、视频播放器和历史版本延迟加载。
- 长评论/任务列表使用分页；超过实际需要后再考虑虚拟滚动。
- 缩略图使用响应式尺寸与懒加载。
- 骨架屏最多覆盖首屏，不让已加载局部继续闪烁。
- ECharts 与视频编辑相关代码拆成异步路由块。

## 10. 前端验收清单

- [ ] 375–428px 无水平滚动。
- [ ] 44px 触控目标均达标。
- [ ] 四 Tab 语义和激活状态一致。
- [ ] 登录、注册、验证码、密码规则完整。
- [ ] 线路五阶段在工作台、详情和对话页语义一致。
- [ ] SSE 生成、停止、断流恢复可用。
- [ ] 视频任务支持生成中、完成、失败、重试。
- [ ] 平台未绑定、过期、不支持、手动发布均有独立状态。
- [ ] 互动空数据与能力不可用不混淆。
- [ ] 看板空值显示 `—`，不制造 0 或演示趋势。
- [ ] 加载、空、失败、禁用、权限、生成中均可独立测试。
- [ ] 协议、隐私与 AI 生成标识可访问。

## 11. 代理私有知识库交接

### 11.1 路由与组件

- 路由：`/profile/knowledge-bases`、`/new`、`/:id`、`/:id/edit`、`/:id/entries/new`、`/:id/entries/:entryId/edit`。
- 选题选择优先用 `/content/topics/new` 内的 `Popup + CheckboxGroup`；引用明细使用对话结果内的 `Collapse/Popup`。
- 业务组件：`ZyKnowledgeDirectory`、`ZyKnowledgeRow`、`ZyKnowledgeEntryForm`、`ZyKnowledgePicker`、`ZyImportStateRow`、`ZyCitationRail`、`ZyAccountScopeNotice`。

### 11.2 隔离与缓存

- 后端从登录态解析当前代理；所有写请求不得携带 `agent_id/owner_id`。
- 跨账号资源不可枚举；对象存储、向量 namespace、异步任务、缓存均按当前代理隔离。
- Pinia 退出或切号时清空知识库列表、选择草稿和引用缓存；引用清单以 `generation_id` 为 key。
- 私有原文不写入 URL、分享元信息、埋点和普通错误上报。

### 11.3 状态与真实性

- 知识库可用态：`empty | processing | ready | partially_ready | failed`；UI 选择态另用 `unselected | selected`。
- 文件能力：`unconfigured | disabled | available`；任务区分上传、排队、处理、可用、失败。
- 选题只提交 `knowledge_base_ids` 与 revision；服务端提交前重新校验归属和状态。
- “已选择”“检索命中”“实际使用”分开。名称、来源、片段数、摘录必须来自当前 `generation_id` 的引用清单。
- `null` 显示 `—/暂不可用`；只有真实 0 才显示 0。

### 11.4 Vant 与移动端

- 列表：`NavBar + Search + PullRefresh + List + Skeleton + Empty`。
- 表单：`Form + Field`；长文本使用原生 textarea 行为。
- 多选：`Popup(position="bottom") + CheckboxGroup + Checkbox`，禁选项使用 `aria-describedby` 说明原因。
- 删除：`ActionSheet + Dialog`，默认焦点为取消，成功后再移除。
- 文件：只有能力 `available` 才启用 `Uploader`。
- 375/390/428px 无横向滚动；触控区 ≥44px；Popup 与底部操作避开安全区和软键盘。

详细字段、请求体、错误码与验收项见 `KNOWLEDGE_BASE_SPEC.md`。
