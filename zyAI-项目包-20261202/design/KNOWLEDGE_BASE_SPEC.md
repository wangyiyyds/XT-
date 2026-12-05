# 智营AI · 代理私有知识库设计与交接规范

> 交付范围：移动端 H5（375–428px）设计、状态与接口建议。本文不代表前后端能力已经开通，不包含业务代码实现。

## 1. 设计结论

知识库是当前登录代理账号的私有创作资料，不新增第五个底部 Tab，也不并入“内容库”的选题、文案、视频产物筛选。

- 主入口：`我的 → 创作资料 → 私有知识库`。
- 就近入口：创建选题页的“资料支线”，用于多选本次希望检索的知识库。
- 结果入口：文案生成结果内的“引用依据”，只展示本次生成任务由服务端返回的真实引用。
- 视觉语言：延续“内容线路图”，用资料支线、站点和连续信息牌表达资料汇入选题的关系；不新增一套知识库专属配色。
- 隐私提示：列表和编辑页常驻“仅当前代理账号可见”；这是产品范围说明，不代替服务端租户校验。

## 2. 账号隔离边界

v1 的“私有”按当前登录主体隔离。

1. 服务端从 JWT/会话解析当前代理账号，前端的 path、query、payload 均不得接受或提交 `agent_id`、`owner_id`。
2. 列表、详情、创建、编辑、删除、条目、选题关联、引用结果都必须在服务端按当前账号重新校验。
3. 跨账号资源 ID 与不存在资源统一不可枚举；建议均返回 `404`。
4. 对象存储路径、向量索引 namespace、缓存键、异步任务与日志同样包含账号作用域，不能只隔离数据库列表。
5. 退出或切换账号时清空 Pinia、请求缓存、选择草稿和引用缓存，禁止短暂展示上一账号数据。
6. 私有原文、来源、条目标题不得写入 URL、分享卡片、前端日志、埋点或普通错误上报。
7. 如果将来支持主子账号共享，必须新增明确 ACL；不能把当前“账号私有”静默改为机构共享。

## 3. 信息架构与路由

```text
/profile
└── /profile/knowledge-bases
    ├── /profile/knowledge-bases/new
    ├── /profile/knowledge-bases/:knowledgeBaseId
    ├── /profile/knowledge-bases/:knowledgeBaseId/edit
    ├── /profile/knowledge-bases/:knowledgeBaseId/entries/new
    └── /profile/knowledge-bases/:knowledgeBaseId/entries/:entryId/edit

/content/topics/new
└── 知识库多选 Popup

/content/topics/:topicId/chat
└── 本次引用 Popup / 折叠面板
```

- 列表可保留“我的”激活语义；详情、编辑、多选、引用明细隐藏 Tabbar。
- 若业务需要可分享的选择页，可使用 `/content/topics/new/knowledge-bases?draft_id=`；默认优先复用 `ZyKnowledgePicker` 底部面板，减少路由跳转。
- 删除采用 `ActionSheet → Dialog`，不新增独立删除路由。
- 从列表返回恢复滚动与搜索；从编辑页返回且有未保存内容时进入统一离开确认。

## 4. 页面结构

### 4.1 私有知识库列表

从上到下：

1. 56px 顶栏：返回、标题“私有知识库”、创建入口。
2. 账号范围提示轨：锁图标 + “仅当前代理账号可见”。
3. 搜索与总数：总数仅在接口返回时显示；未知为 `—`，不转成 `0`。
4. 连续资料站牌：多条知识库共用一个外框与纵向轨道，行高建议 76–84px。
5. 底部固定主动作：“创建知识库”。

每行显示：

- 名称，375px 下允许两行。
- 可用态的图标、文字和颜色。
- 服务端真实的可用条目数、处理中数、失败数；字段为 `null` 时显示 `—`。
- 更新时间；缺失时显示 `—`。
- 44×44px 进入详情热区。

空状态区分：

- 首次空库：“还没有私有知识库” + “创建第一个知识库”。
- 搜索为空：“没有匹配的知识库” + “清除搜索”。
- 接口失败：保留旧列表时局部提示；首载失败显示“重新加载”。
- 无权限：不伪装为空库，显示权限事实与退出/返回动作。

### 4.2 创建/编辑知识库

使用连续表单画布，不套多层卡片：

- 知识库名称，必填。
- 说明，可选。
- 常驻隐私说明：“归属当前登录代理账号，仅本账号可管理。”
- 保存按钮：“创建知识库”或“保存修改”。

字符限制、最大知识库数量只能读取能力接口，不在前端写死臆造值。保存中阻止重复提交；失败保留输入。

### 4.3 知识库详情与条目

顶部展示知识库名称、真实状态和说明；下方分为：

- `知识条目`：连续列表，主动作“粘贴文本”。
- `文件导入`：受能力开关控制。

文本条目显示：

- 标题。
- 用户填写来源；缺失时写“未填写来源”。
- 索引状态：排队中、处理中、可用、失败。
- 服务端返回的真实片段数；未知不显示为 0。
- 更新时间。
- 44×44px 更多菜单，提供编辑、删除和失败项重试。

### 4.4 粘贴文本条目

表单字段：

1. 标题，必填。
2. 来源名称，可选，常驻辅助说明“由用户填写，不代表平台核验”。
3. 知识文本，必填，使用原生 `textarea`，保留换行。
4. 字符计数以用户输入为准；上限来自能力接口。超限不静默截断，保留原文并指出问题。

保存成功只代表“条目已提交”，不能直接显示“已解析”。服务端进入 `queued → processing → ready | failed`。

### 4.5 文件导入预留

能力状态：

| 能力值 | UI |
|---|---|
| `unconfigured` | 禁用入口，写“文件导入尚未配置，可先粘贴文本” |
| `disabled` | 禁用入口，显示服务端原因 |
| `available` | 才渲染可操作 Uploader、真实类型和大小限制 |

任务状态：

```text
uploading → uploaded → queued → processing → ready | failed
```

- 上传完成不等于解析完成。
- 没有真实百分比时使用不定进度和“正在处理”，不得前端假进度。
- 只有服务端返回 `ready` 才写“可用于生成”。
- 文件名、大小、类型、进度、完成时间、片段数和失败原因均来自服务端。

### 4.6 删除

操作链：

1. 详情页“更多操作”。
2. ActionSheet 选择“删除知识库”。
3. Dialog 显示具体库名、真实条目数和影响；默认焦点放“取消”。
4. 确认按钮明确写“删除知识库”，提交中禁用重复点击。
5. 服务端成功后才从列表移除；失败保留原项和上下文。

历史引用的保存或清除必须由后端定义。UI 不承诺删除后历史引用一定保留；若后端保存引用快照，可按快照显示。

## 5. 创建选题时多选知识库

在选题输入区和常用方向之间加入“资料支线”：

```text
○── 引用私有知识库（可选）        未选择 / 已选 N 个  ›
```

选择面板：

- 72–78dvh 底部 Popup。
- 56px 标题区、44px 搜索、可滚动连续列表、安全区操作栏。
- 使用真实 `CheckboxGroup/Checkbox`。
- 默认不选；只有恢复已保存草稿时恢复选择。
- 底部显示“未选择”或真实“已选 N 个”，动作“确认使用”。
- 无接口上限时不写最大可选数量；上限来自 `limits.max_knowledge_bases_per_topic`。

### 5.1 可用态与选择态正交

| 知识库可用态 | 是否可选 | 文案 |
|---|---:|---|
| `ready` | 是 | “可用于生成” |
| `partially_ready` | 是 | “仅引用已就绪内容” + 真实数量 |
| `empty` | 否 | “空库 · 添加知识后可选” |
| `processing` | 否 | “资料处理中” |
| `failed` | 否 | “处理失败” + 查看/重试入口 |

选择态只使用 `unselected | selected`，不能覆盖可用态。

提交前服务端重新校验归属、revision 和可用态。已选库随后失效时保留失效项并说明原因，要求用户移除或重试；禁止静默移除。建议返回 `409 KNOWLEDGE_CONTEXT_STALE`。

## 6. 生成文案时的真实引用

必须区分三个概念：

1. `requested/selected`：创建选题时希望检索的知识库。
2. `matched`：检索命中的片段。
3. `used`：实际送入本次生成上下文的片段。

显示规则：

- 生成前：“已选择 N 个知识库，实际引用以生成结果为准。”
- 生成中：只有服务端 stage 为 `retrieving` 时显示“正在检索知识库”。
- 生成完成且有真实清单：显示知识库名称快照、`matched_fragment_count`、`used_fragment_count`。
- 完成且服务端明确 `no_match`：“本次未检索到可引用片段。”
- 未选择且服务端明确 `not_requested`：“本次未使用私有知识库。”
- 接口缺字段/清单不可用：“本次未返回引用明细。”
- 检索失败后降级生成：仅当服务端返回 `fallback_without_knowledge`，显示“知识库检索失败，本次文案未使用知识库。”

禁止：

- 根据选择数量推算引用数量。
- 用匹配数冒充实际使用数。
- 从 AI 文案中猜测来源或截取文字冒充引用。
- 重生成时复用上一版本的引用清单。
- 服务端未返回摘录时自行生成占位引文。

每次引用结果绑定 `generation_id`；若需历史可追溯，后端保存知识库名、条目标题、来源和摘录快照。

## 7. 状态机

### 7.1 页面

```text
idle → loading → loaded(nonempty | empty)
                 ↘ failed
```

下拉刷新失败时保留旧数据并局部提示，不把旧列表清空。

### 7.2 知识库 CRUD

```text
viewing → editing(dirty) → submitting → saved | save_failed
viewing → confirm_delete → deleting → removed | delete_failed
```

### 7.3 条目

```text
local draft | invalid
→ submitting
→ queued
→ processing
→ ready | failed

failed → retrying → queued
```

编辑已就绪条目后，旧 revision 是否在新 revision 处理完成前继续可用，必须由后端明确；前端不猜。

### 7.4 引用

```text
not_requested
requested → pending → retrieving → completed | failed
```

`completed` 与 `used_base_count = 0` 同时成立，才可写“本次生成未引用知识库内容”。字段缺失不可显示 0。

## 8. API 建议

### 8.1 能力

```http
GET /api/v1/knowledge-base-capabilities
```

```ts
interface KnowledgeBaseCapabilities {
  enabled: boolean
  text_entry_enabled: boolean
  file_import: {
    state: 'unconfigured' | 'disabled' | 'available'
    reason: string | null
    accept_types: string[] | null
    max_size_bytes: number | null
  }
  limits: {
    max_bases_per_agent: number | null
    max_entries_per_base: number | null
    max_text_chars: number | null
    max_knowledge_bases_per_topic: number | null
  }
}
```

### 8.2 知识库与条目

```http
GET    /api/v1/knowledge-bases
POST   /api/v1/knowledge-bases
GET    /api/v1/knowledge-bases/{id}
PATCH  /api/v1/knowledge-bases/{id}
DELETE /api/v1/knowledge-bases/{id}

GET    /api/v1/knowledge-bases/{id}/entries
POST   /api/v1/knowledge-bases/{id}/entries
GET    /api/v1/knowledge-bases/{id}/entries/{entryId}
PATCH  /api/v1/knowledge-bases/{id}/entries/{entryId}
DELETE /api/v1/knowledge-bases/{id}/entries/{entryId}
POST   /api/v1/knowledge-bases/{id}/entries/{entryId}/retry
```

```ts
interface KnowledgeBaseSummary {
  id: string
  name: string
  description: string | null
  availability_status: 'empty' | 'processing' | 'ready' | 'partially_ready' | 'failed'
  is_selectable: boolean
  status_reason: string | null
  entry_counts: {
    total: number | null
    ready: number | null
    processing: number | null
    failed: number | null
  }
  usable_fragment_count: number | null
  revision: number
  updated_at: string | null
  is_deletable: boolean
  delete_block_reason: string | null
}

interface KnowledgeEntry {
  id: string
  knowledge_base_id: string
  source_type: 'text' | 'file'
  title: string
  source_label: string | null
  source_url: string | null
  ingestion_status: 'queued' | 'processing' | 'ready' | 'failed'
  processing_progress: number | null
  status_reason: string | null
  fragment_count: number | null
  content_preview: string | null
  revision: number
  updated_at: string | null
}
```

正文仅在条目详情/编辑接口返回；列表只返回安全的服务端摘要。`source_label` 是用户自述来源，不代表平台核验。

请求体示例：

```json
POST /knowledge-bases
{"name":"…","description":null}

POST /knowledge-bases/{id}/entries
{"source_type":"text","title":"…","source_label":null,"content":"粘贴原文","expected_base_revision":3}

PATCH /knowledge-bases/{id}/entries/{entryId}
{"title":"…","source_label":"…","content":"…","expected_revision":2}
```

所有请求均不含 `agent_id`。

### 8.3 选题与引用

```http
GET /api/v1/knowledge-bases/selectable
PUT /api/v1/topics/{topicId}/knowledge-context
POST /api/v1/topics/{topicId}/chat
GET /api/v1/generations/{generationId}/references
```

```json
PUT /topics/{topicId}/knowledge-context
{"knowledge_base_ids":["kb_…"],"expected_revision":4}

POST /topics/{topicId}/chat
{"message":"…","conversation_id":"…","knowledge_context_revision":5}
```

```ts
interface GenerationReferences {
  generation_id: string
  status: 'not_requested' | 'pending' | 'retrieving' | 'completed' | 'failed'
  generation_mode: 'grounded' | 'no_knowledge_selected' | 'fallback_without_knowledge' | null
  selected_base_count: number | null
  used_base_count: number | null
  matched_fragment_count_total: number | null
  used_fragment_count_total: number | null
  items: Array<{
    knowledge_base_id: string | null
    knowledge_base_name_snapshot: string
    matched_fragment_count: number
    used_fragment_count: number
    entry_count: number | null
  }>
  fragments: Array<{
    fragment_id: string
    entry_id: string | null
    entry_title_snapshot: string | null
    source_snapshot: string | null
    excerpt: string | null
  }>
  unused_selected?: Array<{
    knowledge_base_id: string
    knowledge_base_name_snapshot: string
  }>
  error_summary: string | null
}
```

SSE 建议事件：`context`、`stage(retrieving)`、`references`、`done`，均携带 `generation_id`。断流恢复读取最终 references 接口，不沿用前端暂存推断。

推荐错误码：

- `KNOWLEDGE_BASE_NOT_FOUND`
- `KNOWLEDGE_BASE_NOT_READY`
- `KNOWLEDGE_BASE_LIMIT_EXCEEDED`
- `ENTRY_PROCESSING_FAILED`
- `FILE_IMPORT_NOT_CONFIGURED`
- `KNOWLEDGE_CONTEXT_STALE`
- `REFERENCE_MANIFEST_UNAVAILABLE`

前端映射为可理解文案，不显示堆栈或私有 ID。

## 9. Vue3 + Vant 交接

| 场景 | Vant 基础组件 | 业务封装 |
|---|---|---|
| 列表 | `NavBar`、`Search`、`PullRefresh`、`List`、`Skeleton`、`Empty` | `ZyKnowledgeDirectory`、`ZyKnowledgeRow` |
| 创建/编辑 | `Form`、`Field`、`Button` | `ZyKnowledgeBaseForm` |
| 条目 | `Tabs`、`List`、`ActionSheet` | `ZyKnowledgeEntryRow`、`ZyKnowledgeEntryForm` |
| 文件能力 | `Uploader` | `ZyImportCapability`、`ZyImportStateRow` |
| 多选 | `Popup`、`CheckboxGroup`、`Checkbox`、`Search` | `ZyKnowledgePicker` |
| 删除 | `ActionSheet`、`Dialog` | `ZyDangerConfirm` |
| 引用 | `Collapse`、`Popup` | `ZyCitationRail`、`ZyReferenceSummary` |
| 私有范围 | 普通语义容器 | `ZyAccountScopeNotice` |

Pinia 建议拆分：

- `knowledgeStore`：按当前账号会话保存列表、能力、分页与详情。
- `topicDraftStore`：保存 `knowledge_base_ids` 与 `knowledge_context_revision`。
- `generationStore`：引用清单以 `generation_id` 为 key，不能以 topic 为唯一 key。

缓存不保存完整私有原文；退出/切换账号必须清空。

## 10. 响应式与无障碍

- 375px：16px 边距；名称允许两行；状态移到辅助行；面板按钮最小 44px。
- 390px：设计基准；内容宽 358px。
- 414–428px：20px 边距；不放大字号，只增加可见摘要长度。
- 三种宽度无横向滚动；长 URL 与连续字符使用 `overflow-wrap:anywhere`。
- 返回、更多、关闭、编辑、删除、复选、清除搜索、重试的热区均 ≥44×44px。
- 多选使用真实复选框语义；禁选项通过 `aria-describedby` 关联常驻原因。
- 状态使用图标、文字、颜色三重表达。
- 焦点样式：`2px solid #087D77`，offset 2px。
- `aria-live="polite"` 播报处理状态与引用清单变化；失败区域可感知，Toast 不是唯一反馈。
- 删除 Dialog 限制焦点，关闭后焦点回到触发按钮。
- 微信软键盘使用 `visualViewport` 协调底部操作栏；Popup 锁定背景滚动并恢复位置。
- `pageshow/visibilitychange` 后刷新处理状态与选择资格。

## 11. 原型数据边界

- 原型里的知识库名称、数量、时间均为“结构示意”或 `—`，不代表已有真实资料。
- 正式界面无数据时必须显示高质量空状态，不能塞演示库或假条目。
- 真实 0 可以显示 0；字段未知必须为 `null` 并显示 `—/暂不可用`。
- 任何解析状态、百分比、片段数、引用数、来源、摘录、失败原因都以服务端为准。
- 文件导入未接通时保持禁用。
- 已选择不等于已引用；未返回引用清单不等于引用 0 条。

## 12. 交付验收

- [ ] 账号私有范围在接口、异步任务、缓存与对象存储均落实。
- [ ] 前端所有知识库写请求不含 `agent_id`。
- [ ] 列表、创建、编辑、删除、条目和文件预留状态完整。
- [ ] 选题支持多选，空库/处理中/失败不可选且有原因。
- [ ] “已选择”和“实际引用”在结构和文案上分离。
- [ ] 引用清单绑定 `generation_id`，未返回时不推算。
- [ ] 375/390/428px 无横向滚动，触控区 ≥44px。
- [ ] 微信返回、软键盘、切号和网络恢复有验证用例。
- [ ] 原型与正式界面均不携带虚构知识库、解析成功或引用数据。
