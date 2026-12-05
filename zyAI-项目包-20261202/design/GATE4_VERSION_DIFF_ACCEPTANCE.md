# TKT-AI-101-UI · Gate 4 验收记录

验收日期：2026-08-01  
范围：多账号内容差异对比＋不可覆盖版本树  
原型入口：`prototype/index.html#matrixversions`  
环境：Windows 11、Codex 内置浏览器、移动视口高 844px

## 1. 本门只回答的问题

用户能否在同一页面明确辨认只读原稿、当前子版本、`parent_package_id` 与改稿类型，并逐账号核对内容视角、开场钩子、语气、CTA 和实际引用变化。

本门不进入转视频、真实平台发布、生产操作，也未修改 `backend`、`frontend` 或 `qa`。

## 2. 冻结事实与数据边界

- `generation_type`：`original / matrix_variant / rewrite`。
- `rewrite_type`：`condense / stronger_hook / audience_resonance / refresh`。
- `parent_package_id` 表达父子关系；改稿只能生成子版本，原稿不可覆盖。
- 账号名称、版本 ID、创建时间、改稿类型、内容、账号数量和 citation 数量未返回时均显示 `—/待接口返回`。
- 实际引用变化只读取父版本和当前版本各自完整的 generation citation 清单，不由前端根据知识库选择、命中或文本差异推断。

依据为只读的 `backend/app/services/content_marketing_contract.py`、`backend/app/models.py` 与 `frontend/src/types/contentMarketing.ts`；本门未修改这些文件。

## 3. 5—10 分钟人工验收

1. 打开原型，在 390×844px 首屏指出只读原稿、当前子版本、父子关系和改稿类型。
2. 确认主操作为“新建子版本”，页面没有覆盖或保存回原稿的入口。
3. 使用原型 A/B/C 三个非真实验收槽位，确认任意两个账号均可分别选择为基准和对比，同账号自比被阻止；真实账号数量仍显示 `—/待接口返回`。
4. 确认视角、钩子、语气、CTA 和实际引用变化位于同一张三列表；引用变化的基准端、对比端分别显示自己的父→当前 citation 事实或 `本次未返回引用明细`。
5. 切换 `loading / empty / failed / partial / forbidden / weak`，确认状态互斥；`partial` 仅允许选择已返回账号且不允许改稿，`forbidden` 不展示摘要，`weak` 保留账号选择和快照并禁用两个选择器及两个版本动作。
6. 在 375 / 390 / 428px 检查无横向溢出、可见热区不小于 44px、底部操作不遮挡最后一个状态控件。

任一出现原稿可覆盖、父子关系混淆、3个以上账号不能任意两两比较、基准端不清、逐账号引用变化被合并/前端推断、无权限泄露、弱网仍可切换账号或创建版本、横向溢出，即退回。

## 4. 浏览器量化证据

| 验收项 | 375 | 390 | 428 |
|---|---:|---:|---:|
| `document.scrollWidth === innerWidth` | 通过 | 通过 | 通过 |
| 页面滚动区无横向溢出 | 通过 | 通过 | 通过 |
| 可见交互热区 | 12 个，全部 ≥44px | 12 个，全部 ≥44px | 12 个，全部 ≥44px |
| 重复 ID | 0 | 0 | 0 |
| 最后状态区底边 / 操作栏顶边 | 686 / 752px | 686 / 752px | 686 / 752px |

七态 `ready / loading / empty / failed / partial / forbidden / weak` 逐态切换后均只有一个 `aria-pressed=true`：

- R2 的三个非真实账号槽位已完成 A/C、B/C 与同账号自比反验；任意两个槽位可分别设为基准和对比，同账号选择会自动回退到另一个可用账号，基准标签始终保留。
- `loading / empty / failed / forbidden` 隐藏版本与账号内容；隐藏操作实际尺寸为 `0×0`。
- `partial` 保留已返回结构，只开放已返回账号槽位，底部只显示“返回任务进度”，不显示创建子版本。
- `forbidden` 不展示任务、账号、版本或引用结构。
- `weak` 保留当前基准/对比账号、版本树与账号差异快照；两个账号选择器、“查看只读原稿”和“新建子版本”均为原生 `disabled`。
- “实际引用变化”现为三列表内的独立一行；基准端和对比端分别显示自己的父→当前 citation 状态，未返回时分别显示 `本次未返回引用明细`。
- 三档页面控制台错误均为 0；HTML 脚本语法、关键入口与重复 ID 静态检查通过。

## 5. 视觉与文件证据

截图：

- `visuals/mobile-matrix-version-diff-375.png`
- `visuals/mobile-matrix-version-diff-390.png`
- `visuals/mobile-matrix-version-diff-428.png`
- `visuals/mobile-matrix-version-diff-partial-390.png`

Impeccable 检测未发现 Gate 4 新增问题；仍报告全原型既有的桌面设备框阴影、既有不定进度动画和全文破折号密度提示。本门没有新增彩色光晕或循环动画，也未扩大修改旧页面。

未执行真实接口、真实认证账号、真实弱网请求或生产发布联调；本交付仅为设计原型与可实施交接，前端不得把原型状态切换器或占位文案当作业务数据。

## 6. 独立视觉终检

Gate04 R2 独立差分终检通过：双账号选择器、同账号自比阻止、`partial` 槽位边界、`weak` 选择保留与原生禁用、逐账号 citation 两列均闭环；375/390/428 与 partial 成图未发现材料性缺陷，可进入 `Review`。
