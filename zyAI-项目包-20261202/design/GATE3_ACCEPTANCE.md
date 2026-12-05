# TKT-AI-101-UI · Gate 3 验收记录

验收日期：2026-08-01  
范围：结构化内容包的合规与真实引用分层  
原型入口：`prototype/index.html#matrixpackage`  
环境：Windows 11、Chrome 150.0.7871.187、移动视口高 844px

## 1. 本门只回答的问题

用户能否在 10 秒内判断内容包是否可用，并区分：

1. 创建时固化的知识库 `revision` 检索范围；
2. 服务端检索命中结果；
3. 仅由本次 `generation_id` 返回的实际 citation；
4. 因无证据高风险主张触发的不可绕过合规阻止。

本门不进入账号差异、版本树、类型化改稿、转视频或真实发布。

## 2. 冻结事实依据

- 内容包状态：`draft / evidence_required / compliance_blocked / ready_for_review / confirmed`。
- 任务部分结果：`partial`，不是成功，已有结果保持只读。
- 实际引用完整字段：`generation_id / knowledge_base_id / knowledge_base_revision / document_id / chunk_id / source_label / excerpt / matched_fragment_count / used_fragment_count`。
- `used_fragment_count < 1`、字段不完整或匹配数小于使用数时，不得显示为实际 citation。
- 本 Ticket 不接受任何真实发布字段或动作。

依据文件：

- `backend/app/services/content_marketing_contract.py`
- `backend/app/services/matrix_compliance.py`
- `frontend/src/types/contentMarketing.ts`
- `frontend/src/views/content/MatrixDailyCreateView.vue`

上述前后端文件均只读，本门未修改业务源码。

## 3. 5—10 分钟人工验收

1. 打开原型，确认默认结论为“不可用于发布 · 合规阻止”，并能找到检索范围、命中结果和实际引用三层。
2. 切换加载、空、失败、无权限：证据链不渲染；无权限不显示任务、知识库或引用摘要。
3. 切换 `partial`：标题明确“不可视为成功”，只有返回任务进度，没有确认或发布动作。
4. 切换 `evidence_required / ready_for_review / compliance_blocked`：稳定枚举、中文结论和恢复动作一一对应；`ready_for_review` 不写成已确认或已发布。
5. 在强阻止态开启弱网：结论、revision、命中与 citation 快照保持，底部动作全部禁用。
6. 分别以 375 / 390 / 428px 检查页面；最后滚到底部，确认状态演示器位于固定操作栏上方。

任一出现选择范围冒充引用、`partial` 冒充成功、强阻止可绕过、无权限泄露摘要、弱网清空证据或横向溢出，即退回。

## 4. 自动与目视证据

浏览器脚本对三档宽度和八态执行一次有界检查，结果：

| 验收项 | 375 | 390 | 428 |
|---|---:|---:|---:|
| 文档宽度等于视口 | 通过 | 通过 | 通过 |
| 页面滚动区无横向溢出 | 通过 | 通过 | 通过 |
| 可见交互热区均不小于 44px | 通过 | 通过 | 通过 |
| 重复 ID | 0 | 0 | 0 |
| 默认状态 | `compliance_blocked` | `compliance_blocked` | `compliance_blocked` |

八态 `loading / empty / failed / forbidden / partial / evidence_required / ready_for_review / compliance_blocked` 均能独立切换并命中对应闸门；前四态隐藏证据链，弱网保留三项事实快照且禁用全部底部状态动作。滚动到底后，最后一个状态控件底边为 712px，固定操作栏顶边为 752px，未被遮挡。浏览器控制台与页面运行错误为 0。

截图：

- `visuals/mobile-matrix-package-compliance-375.png`
- `visuals/mobile-matrix-package-compliance-390.png`
- `visuals/mobile-matrix-package-compliance-428.png`
- `visuals/mobile-matrix-package-partial-390.png`

四张截图已按原始分辨率目视复核：文字无裁切，375px 状态枚举可换行，428px 不被拉成双栏，强阻止不只依赖红色。

## 5. 设计检测与未测项

Impeccable 机械检测已执行一次，无 Gate 3 特有阻断项；报告 3 个全原型既有提示：全文破折号密度、桌面设备框既有阴影、既有不定进度动画。它们不位于本门新增内容，不在本 Ticket 内扩大修改。

未执行真实接口、真实认证账号、弱网请求和生产发布联调；本交付是设计原型与验收稿，前端实施仍需消费服务端真实状态，不能照搬原型演示数据或控件为业务能力。
