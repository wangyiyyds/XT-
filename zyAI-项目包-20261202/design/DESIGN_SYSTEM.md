# 智营AI移动端设计系统

## 1. 方向合同

**THESIS**：用一张“内容线路图”替代常见的 AI 渐变数据后台。每条内容都有当前位置、下一站、异常与人工确认点。

**OWN-WORLD**：冷雾灰作为线路图纸，深墨蓝承载文字，信号青只表示当前/主动作，琥珀表示等待，红色仅用于失败；卡片像站台信息牌，线、站点、箭头和时间标签构成主要视觉语言。

**STORY**：用户先看清任务在哪一站，再处理最需要人工确认的事项，然后从一句话进入新的内容生产线。

**FIRST VIEWPORT**：顶部为品牌与通知，中间是一条横向五站生产线路，下方是按优先级排列的任务队列，底部输入区用于发起选题。

**FORM**：内容线路图，源自第 7 个方向候选；工作台采用横向全线总览，任务详情采用纵向线路，对话页采用侧边线路与方案抽屉。方向种子 `a92ef871`。

## 2. 使用场景决定的光线

用户会在办公室、通勤或拍摄现场频繁查看任务。默认使用浅色界面，保证微信浏览器和户外环境的可读性；深色只用于视频预览区域，不提供全局暗色作为 v1 必需项。

## 3. 颜色 Token

| Token | 值 | 用途 |
|---|---:|---|
| `--zy-color-brand` | `#087D77` | 主按钮、当前站、选中状态 |
| `--zy-color-brand-press` | `#066A65` | 按压态 |
| `--zy-color-brand-soft` | `#E5F3F1` | 选中底、AI 消息、轻提示 |
| `--zy-color-ink` | `#102638` | 一级文字 |
| `--zy-color-text` | `#334B5D` | 正文 |
| `--zy-color-muted` | `#5F7483` | 辅助文字，白底对比度满足普通小字号文字要求 |
| `--zy-color-placeholder` | `#7B8E9B` | 输入占位 |
| `--zy-color-bg` | `#F3F6F8` | 页面背景 |
| `--zy-color-surface` | `#FFFFFF` | 主表面 |
| `--zy-color-surface-2` | `#EAF0F3` | 工具条、禁用区 |
| `--zy-color-line` | `#D8E2E7` | 分隔线、表单边界 |
| `--zy-color-success` | `#217653` | 完成/成功 |
| `--zy-color-success-soft` | `#E8F4EE` | 成功背景 |
| `--zy-color-warning` | `#A65F08` | 等待/风险 |
| `--zy-color-warning-soft` | `#FFF2DE` | 等待背景 |
| `--zy-color-danger` | `#C53F47` | 失败/破坏动作 |
| `--zy-color-danger-soft` | `#FCEBED` | 错误背景 |
| `--zy-color-info` | `#2C65A7` | 普通通知、链接 |
| `--zy-color-scrim` | `rgba(16,38,56,.48)` | 遮罩 |

平台色只用于平台 Logo 和来源标签，不接管整块页面：

- 抖音：使用官方图标原色，小面积出现。
- 快手：使用官方图标原色，小面积出现。
- 视频号：使用微信体系官方图标色，小面积出现。

## 4. 字体与数字

```css
font-family:
  -apple-system, BlinkMacSystemFont,
  "PingFang SC", "Microsoft YaHei",
  "Noto Sans CJK SC", sans-serif;
font-variant-numeric: tabular-nums;
```

| Token | 字号/行高 | 字重 | 用途 |
|---|---|---:|---|
| `display` | 28/36px | 700 | 登录欢迎、关键任务标题 |
| `title-1` | 22/30px | 700 | 页面标题 |
| `title-2` | 18/26px | 650 | 模块标题 |
| `subtitle` | 16/24px | 600 | 卡片标题、表单标签 |
| `body` | 14/22px | 400 | 正文 |
| `body-strong` | 14/22px | 600 | 关键正文 |
| `caption` | 12/18px | 400 | 时间、来源、辅助信息 |
| `micro` | 11/16px | 500 | 状态标签、线路站名 |

数字、进度与时长使用等宽数字，但不使用整套等宽字体装饰界面。

## 5. 间距与尺寸

### 基础间距

`4 / 8 / 12 / 16 / 20 / 24 / 32 / 40px`

- 页面左右安全边距：16px；428px 宽时可增至 20px。
- 紧密表单组：8–12px。
- 卡片内部：16px。
- 模块之间：24–32px。
- 页面顶部：12–16px；底部保留 `tabbar + safe-area + 16px`。

### 圆角

| Token | 值 | 用途 |
|---|---:|---|
| `radius-xs` | 6px | 小标签内部 |
| `radius-sm` | 10px | 输入、工具按钮 |
| `radius-md` | 14px | 卡片、列表项 |
| `radius-lg` | 18px | 对话输入区、底部面板 |
| `radius-pill` | 999px | 状态胶囊、筛选项；不用作普通卡片 |

### 高度

- 最小触控目标：44×44px。
- 主按钮：48px。
- 普通输入：48px。
- 多行输入：最小 96px，最大 180px 后内部滚动。
- 顶部栏：56px + `env(safe-area-inset-top)`。
- 底部 Tab：58px + `env(safe-area-inset-bottom)`。

## 6. 边界与阴影

- 默认卡片使用 `1px solid var(--zy-color-line)`，不再叠加阴影。
- 浮动输入区、底部操作条使用 `0 8px 24px rgba(16,38,56,.10)`。
- 弹出层使用 `0 16px 48px rgba(16,38,56,.18)`。
- 不使用零偏移彩色光晕，不使用玻璃拟态。

## 7. 线路组件

### 7.1 `ProductionRoute`

五个固定业务站：选题、文案、视频、分发、互动。

状态：

- `completed`：实心成功点 + 对勾 + “完成”。
- `current`：信号青双层站点 + 当前状态文案。
- `waiting`：灰色空心点 + “等待”。
- `blocked`：红色菱形点 + 阻断原因。
- `skipped`：虚线点 + “本次跳过”，仅用于能力确实不适用。

路线横向用于工作台，纵向用于内容任务详情；两者字段完全一致。

### 7.2 `TaskRow`

任务行不做同尺寸卡片墙，使用连续列表和清晰分隔：

- 左：状态点或阶段图标。
- 中：任务标题、阶段、更新时间/错误摘要。
- 右：状态文字与箭头。
- 需人工处理的任务可有浅青背景；失败任务仅错误摘要使用红色。

## 8. 核心组件

| 组件 | 变体 | 关键要求 |
|---|---|---|
| `ZyTopBar` | root/back/search/action | 标题最多一行；返回区 44px |
| `ZyTabBar` | 4 固定项 | 支持角标、安全区；编辑页隐藏 |
| `ZyButton` | primary/secondary/quiet/danger | 默认、按压、加载、禁用齐全 |
| `ZyField` | text/password/sms/textarea | 标签不只靠 placeholder；错误紧邻字段 |
| `ZyStatusTag` | success/current/waiting/error/info | 图标+文字+颜色三重表达 |
| `ZyEmptyState` | first-use/filtered/no-result | 解释原因并给一个主动作 |
| `ZyPermissionGate` | bind/expired/unsupported/plan | 说明能力、原因和下一步 |
| `ZyGenerationBar` | SSE/video/publish | 阶段、进度、耗时说明、取消/重试 |
| `ZyModelOption` | video | 模型名称、可用性、能力摘要、单选状态与不可用原因 |
| `ZyCostQuote` | video | 服务端报价、未知费用、套餐内/免费来源和有效期 |
| `ZyPaymentConfirm` | video | 参数摘要、费用确认、报价令牌过期与最终提交 |
| `ZyPlatformBadge` | douyin/kuaishou/wechat | 同时显示平台名，不能只用图标 |
| `ZyBottomAction` | one/two actions | 避开安全区，键盘弹起时不遮挡输入 |
| `ZySkeleton` | list/detail/chat | 结构与真实布局一致，不居中放大转圈 |
| `ZyKnowledgeDirectory` | private knowledge | 连续资料站牌；多行共用轨道与外框，不做卡片墙 |
| `ZyKnowledgeStatus` | empty/processing/ready/partial/failed | 图标、文字、颜色三重表达；选择态与可用态分离 |
| `ZyKnowledgePicker` | multi-select | Popup + 真实 Checkbox；禁选原因常驻；底部显示真实已选数 |
| `ZyCitationRail` | pending/used/no-match/unavailable | 区分已选择、已匹配和实际使用；只读取服务端引用清单 |
| `ZyAccountScopeNotice` | private | 锁图标 + 当前账号范围说明，不代替服务端隔离 |

## 9. 动效

- 普通状态切换：160ms。
- 底部面板：220ms，`cubic-bezier(.2,.8,.2,1)`。
- 线路站点推进：仅当前站变化时播放一次 240ms 的“点亮→线路延伸”，不循环。
- SSE 文本：直接逐段出现，不做打字机逐字抖动。
- 视频进度：以服务端进度平滑过渡，禁止前端伪造匀速增长。
- `prefers-reduced-motion: reduce` 时取消线路延伸和面板位移，仅保留即时状态变化。

## 10. 响应式规则

| 宽度 | 规则 |
|---|---|
| 375px | 16px 页面边距；五站站名允许 11px；双按钮各占一行或 1:1 |
| 390px | 设计基准；16px 页面边距 |
| 414–428px | 页面边距 20px；表格类数据可多显示一列或更长摘要 |

- 不使用流体大标题；字号固定。
- 横向线路保持五站同屏，站名最多两行。
- 图表高度 220–260px；图例放图表下方。
- 软键盘出现时隐藏底部 Tab，只保留输入区。
- H5 顶部栏考虑微信浏览器返回区域，不放双重返回按钮。

## 11. 知识库“资料支线”

知识库沿用现有线路视觉，作为选题站之前的可选支线：

- 列表使用一块连续“资料站牌”，左侧纵向轨道组织知识库状态，单行 76–84px。
- 选题页以“资料支线”汇入选题输入区，状态为“未选择 / 已选 N 个”。
- 文案结果用“引用支线”连接 AI 消息与真实引用摘要，不另起一组普通白卡片。
- 使用现有信号青、琥珀、危险红和雾灰；不新增知识库专属配色。
- 375px 下名称最多两行，长来源和 URL 使用 `overflow-wrap:anywhere`；所有进入、复选、更多和删除热区不小于 44px。
