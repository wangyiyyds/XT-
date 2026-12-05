# TKT-AI-101-FE R4 可见裁切修订运行证据

- 时间：2026-08-02 22:50:53 +08:00
- 环境：本地 FastAPI `ENVIRONMENT=test`、一次性 SQLite 测试库、console SMS、mock LLM；本地 Vite 前端。
- 真实链路：通过 SMS 开发链注册一次性测试代理并登录；经认证 API 建立规则模板与矩阵身份；从真实创建页提交任务 `#1/#2`，并仅在一次性测试库把 `#1` 置为 `partial` 以展示恢复状态。
- 安全边界：未使用生产账号、生产数据库、付费模型或真实平台；未修改后端、QA、设计源码；未接入 PACKAGE-READ。

## 根因与最小修订

1. 创建页 Vant 单元格标题是 flex 子项，默认 `min-width:auto`；连续长文本撑大标题并把右侧选择控件挤出单元格。修订为 scoped `:deep(.van-cell__title)` 的 `min-width:0` 与 `overflow-wrap:anywhere`。
2. 创建页与任务页的 `overflow-x:clip` 隐藏了真实内部越界，使页面级 `scrollWidth` 产生假通过并在全页采集时丢失右缘。两页均移除该遮蔽；任务页直接 grid 子项补 `min-width:0`。

## 三宽验收

| 页面 | 宽度 | document scroll/client | main scroll/client | 内部溢出 | 可见文字完整 | 固定底栏 | 操作热区 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 创建页 | 375 | 360/360 | 360/360 | 0 | 是 | 0 | 44px |
| 创建页 | 390 | 375/375 | 375/375 | 0 | 是 | 0 | 44px |
| 创建页 | 428 | 413/413 | 413/413 | 0 | 是 | 0 | 44px |
| partial 详情页 | 375 | 360/360 | 360/360 | 0 | 是 | 0 | 44px |
| partial 详情页 | 390 | 375/375 | 375/375 | 0 | 是 | 0 | 44px |
| partial 详情页 | 428 | 413/413 | 413/413 | 0 | 是 | 0 | 44px |

创建页长标题单元格在三宽均满足 `scrollWidth == clientWidth`，选择图标宽度均为 20px；任务正文和失败原因文本块均无内部溢出。两页均无固定底栏，因此正文无底栏遮挡；partial 页两个恢复操作在三宽均为 44px。

## 回归与构建

- `node scripts/test-idempotency-intent.mjs`：32 passed。
- `vue-tsc -b --pretty false`：exit 0。
- `vite build`：exit 0；Vite 5.4.21；997 modules transformed。
- `pnpm-lock.yaml` SHA256：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`（未变）。
- frontend PACKAGE-READ 路径静态匹配：0。

## 源码与证据 SHA256

| 文件 | SHA256 |
|---|---|
| `src/views/content/MatrixDailyCreateView.vue` | `C309557391E2366BCA9FD83291199470C1D3A1C31328AF90947B251707F3BDFC` |
| `src/views/content/MatrixDailyTaskView.vue` | `D7C0FA01F4FE3D8376C27EA6D27674B0AE14A85486EE7F5AE19539C0F1427BEC` |
| `create-375.png` | `FAEA1C95FB55024BA063CCC2E9CE19E68FB58CE76E71FD95ED04F42EE04158FA` |
| `create-390.png` | `B2ADAE2219D7BD99655A8A3192D008A0C306B4647C9DD714978D97E8C7A1CB6A` |
| `create-428.png` | `9E73E00AC24C8AB25E9AEA93726A8350CD660609B090CBBFFBBBEC23AD8BF1BA` |
| `task-partial-375.png` | `9D1D6A56EA5A0396547708EE1BB80070C07B6529C801B5C17479F331CB8A36B8` |
| `task-partial-390.png` | `DC713D16A5DC492E37C3D5C3C1A3B153D4B3884DFEA9E8BD32121359D68D7233` |
| `task-partial-428.png` | `FCC79F6C925E56DF355C937D10648E1B0B09ACDFACDFC11FBFDA0D12842332E7` |

原始测量见 `runtime-measurements.json`。
