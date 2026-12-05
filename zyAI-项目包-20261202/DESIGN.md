# Design Direction

实现采用 UI 设计师确定的“内容线路图”方向，让用户随时看清“选题 → 文案 → 视频 → 分发 → 互动”的当前位置、下一步和阻塞原因。

## Core Pattern

- 底部导航固定为：工作台、内容、互动、我的。
- 工作台采用横向生产线路、任务队列和单一主行动。
- 任务详情采用纵向进度线；对话创作页把结构化方案放在抽屉中编辑。
- 未知进度使用不定进度；无真实数据使用“—”或明确空状态。
- 未取得平台授权时只展示能力说明和接入条件，不展示虚假成功状态。

## Visual Tokens

- Brand: `#087D77`
- Ink: `#102638`
- Background: `#F3F6F8`
- Surface: `#FFFFFF`
- Line: `#D8E2E7`
- Warning: `#A65F08`
- Danger: `#C53F47`
- 正文最小 14px，关键触控目标至少 44×44px，目标视口 375–428px。

## Full Handoff

完整规范以 `design/` 目录为准：

- `design/DESIGN_SYSTEM.md`
- `design/INFORMATION_ARCHITECTURE.md`
- `design/SCREEN_AND_STATE_SPEC.md`
- `design/VUE3_VANT_HANDOFF.md`
- `design/prototype/index.html`

