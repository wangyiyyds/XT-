# 智营AI移动端 H5 设计交付

本目录是《AI内容营销自动化平台》的独立设计交付，不包含前后端业务实现。

## 文件索引

- `PRODUCT.md`：产品事实、边界和不可虚构内容。
- `INFORMATION_ARCHITECTURE.md`：四个底部 Tab、页面层级、核心任务流和建议路由。
- `DESIGN_SYSTEM.md`：视觉方向、颜色、字体、间距、圆角、组件与响应式 Token。
- `SCREEN_AND_STATE_SPEC.md`：登录注册、工作台、内容生成、视频、分发、互动、看板、设置及完整状态规范。
- `VUE3_VANT_HANDOFF.md`：Vue3 + Vant 组件映射、实现边界和验收清单。
- `KNOWLEDGE_BASE_SPEC.md`：代理私有知识库的信息架构、页面、状态机、API 字段、隔离和不可虚构边界。
- `MATRIX_DAILY_SPEC.md`：矩阵日更创建、任务进度及内容包合规/真实引用的逐门规范。
- `GATE3_ACCEPTANCE.md`：Gate 3 的三宽、八态、弱网与强阻止验收记录。
- `prototype/index.html`：可交互手机端视觉稿，可切换 20 个核心页面/状态，包含视频模型与代理私有知识库，并通过底部 Tab 演示工作台、内容、互动、我的之间的切换。
- `visuals/mobile-composition-options.png`：三种构图探索；最终采用 B 作为工作台、A 作为任务详情、C 作为对话创作页。
- `visuals/mobile-workspace-390.png`、`mobile-content-390.png`、`mobile-chat-390.png`、`mobile-inbox-390.png`：390px 移动端验收截图。
- `visuals/mobile-video-model-390.png`、`mobile-video-model-states-390.png`、`mobile-video-payment-confirm-390.png`：视频模型选择、五类状态和二次付费确认视觉稿。
- `visuals/mobile-video-model-375.png`、`mobile-video-payment-confirm-428.png`：375px 与 428px 边界宽度验收截图。
- `visuals/mobile-knowledge-list-390.png`、`mobile-knowledge-editor-390.png`、`mobile-knowledge-picker-390.png`、`mobile-knowledge-citations-390.png`、`mobile-knowledge-states-390.png`：知识库管理、文本条目、多选、真实引用与状态视觉稿。
- `visuals/mobile-knowledge-picker-375.png`、`mobile-knowledge-editor-428.png`：知识库功能边界宽度验收截图。
- `visuals/mobile-matrix-package-compliance-375.png`、`mobile-matrix-package-compliance-390.png`、`mobile-matrix-package-compliance-428.png`：内容包合规强阻止的三档验收截图。
- `visuals/mobile-matrix-package-partial-390.png`：任务 `partial` 不冒充成功且已有结果只读的验收截图。
- `visuals/desktop-prototype-viewer.png`：桌面评审视图。

## 使用方式

直接用浏览器打开 `prototype/index.html`。桌面浏览器会显示 390×844 设备框与页面选择器；375–428px 视口会自动进入无设备框的真实 H5 布局。

## 事实边界

- 所有展示数字均使用 `—`、`等待接口数据` 或带“结构示意”的内容，不代表真实经营数据。
- 抖音、快手、视频号均不得默认显示为已授权。
- 视频号 v1 默认是“引导手动发布”；未取得开放能力前不能出现“一键自动发布成功”。
- 快手私信以及视频号评论/私信能力必须由接口返回的能力开关决定。
- AI 生成、平台审核、发布和回复都必须显示真实任务状态，不能用纯前端假进度掩盖失败。
- 私有知识库仅归属当前登录代理账号；前端不得提交 `agent_id`，选题“已选择”不得冒充生成“已引用”。
- 文件导入未配置时保持禁用；解析状态与引用片段数都必须来自服务端。
