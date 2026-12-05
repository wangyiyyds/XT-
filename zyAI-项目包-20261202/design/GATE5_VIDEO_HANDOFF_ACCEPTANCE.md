# TKT-AI-101-UI / Gate 05 R1 验收记录

## 唯一修订

`package confirmed` 只证明口播内容可用，不能推出已经存在完整 ScriptPlan。真实视频入口 `/content/scripts/:id/video` 只有在服务端返回并核验当前代理所属、状态为 `confirmed` 的真实 `script_id` 后才开放。

原型：`prototype/index.html#matrixhandoff`

## 390px 默认关键视图

- 标题：`视频制作交接`
- 副标题：`分镜前置门 · 尚未创建视频`
- 首屏结论：`内容已确认 · 需要准备分镜`
- 四阶段：内容已确认 → 准备分镜 → 视频任务尚未创建 → 平台发布尚未开始
- ScriptPlan：`script_id — · 未核验`
- 主操作：`进入分镜准备`
- 底部提示：`内容已确认，不代表已有可用分镜`
- 模板、模型、时长、画幅、费用、配音、素材保持 `—/待接口返回`

默认页不得跳 `#model`，不得声称已进入制作、已创建视频、已计费或已发布。

## 两级前置门

| 前置门 | 服务端事实 | 主操作 | 视频入口 |
|---|---|---|---|
| `requires_script_plan`（默认） | package confirmed；script_id 缺失或未核验 | 进入分镜准备 | 禁止，点击后仍停留本页 |
| `verified_script_plan` | 服务端已核验当前代理所属的 confirmed script_id | 进入视频制作 | 允许进入既有视频制作页 |

`verified_script_plan` 是非生产反验状态，不代表设计稿内存在真实 script_id；生产只能消费服务端返回值，不能由前端拼接或从 package 推断。

## 原七态回归边界

| 状态 | 内容摘要 | 底部动作 | 失败条件 |
|---|---|---|---|
| loading | 隐藏 | 返回内容包 | 提前显示旧摘要 |
| empty | 隐藏 | 返回内容包 | 写成草稿/引用数量为 0 |
| failed | 隐藏 | 返回、重试 | 用旧快照冒充本次读取 |
| forbidden | 零摘要 | 返回内容页 | 泄露 package/account/content |
| weak | 保留默认分镜前置门快照 | 两个动作原生禁用 | 清空快照或仍能进入 |
| ineligible | 隐藏 | 返回内容包 | draft/evidence_required/compliance_blocked/ready_for_review 任一可转交 |

加上 `requires_script_plan` 与 `verified_script_plan` 共八个互斥验收表现；没有新增真实后端枚举。

## R1 静态与浏览器证据

- [x] 默认 `requires_script_plan` 下主按钮为 `进入分镜准备`
- [x] 默认点击后 URL 仍为 `#matrixhandoff`，`#model` 导航次数为 0
- [x] `verified_script_plan` 下主按钮才变为 `进入视频制作`
- [x] verified 点击后 `#model` 导航次数为 1
- [x] 其余状态互斥，无权限摘要 0×0，弱网快照保留且双动作 disabled
- [x] 390×844 横向溢出为 0，所有可见交互热区不小于 44px
- [x] 控制台错误为 0；脚本可解析、无重复 ID
- [x] 390px 默认关键图已更新
- [x] Impeccable finish 复核通过或只有既有非阻断提示

本门不验收 375/428，不修改 frontend/backend/qa/Tickets，不创建视频、不调用模型、不计费、不发布。

浏览器实测：默认点击前后 URL 均为 `#matrixhandoff`、模型页不可见；verified 点击后 URL 为 `#model`、模型页可见。八态均 `overflowX=0`、可见小热区数量为 0；forbidden 摘要 0×0；weak 保留 358×591px 默认分镜前置门快照且双动作禁用；控制台错误为 0。

Impeccable finish 独立结论：`persistence=pass / fidelity=faithful / ceiling=reached / material_fixes=无`。保持 `package confirmed ≠ confirmed ScriptPlan`、默认“进入分镜准备”、verified 后才出现“进入视频制作”的事实边界。
