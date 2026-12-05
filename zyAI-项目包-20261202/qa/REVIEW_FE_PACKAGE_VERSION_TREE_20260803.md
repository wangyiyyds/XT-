# TKT-AI-101-QA / FE账号内容包版本树独立复验

## 决定

**APPROVE**。该决定只放行冻结的前端只读版本树与账号切换显示；不放行共享改稿持久化、视频生成、模型、计费或发布。

## 环境与冻结SHA

- Windows；Node.js `v24.14.0`；Vite `5.4.21`。
- `frontend/src/utils/packageRead.ts`：`A8F08CDFF1578F3FBD10BED69D6285C868C62524450BC4582CCBBFC208C9AF8F`
- `frontend/src/views/content/MatrixDailyTaskView.vue`：`34FBD7FE1051784674B85D4DC2CF07294FE31BD77A311362E9C8FEB9A231A8D2`
- `frontend/scripts/test-package-version-tree.mjs`：`91B8A31D461691E2A4A55DAF706EC7C0520F4D95F2CC9E0D409A849042667FE4`
- `frontend/package.json`：`6795CF1EF821A5E3DB5912B359D8AF6C84EF4BEF2543514DE75A12060B43C58A`
- `frontend/pnpm-lock.yaml`：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`
- 独立入口 `qa/test_fe_package_version_tree_gate.mjs`：`87711854A8F84DAAD68E99562FCD766EBBAA17A88D7919FD5FAB3397DDED9D3E`

## 命令、预期与实际

| 命令 | 预期 | 实际 | 退出码 |
|---|---|---|---|
| `node qa/test_fe_package_version_tree_gate.mjs` | 独立契约、父链、账号、迟到和页面边界通过 | `independent checks passed` | 0 |
| `node frontend/scripts/test-package-version-tree.mjs` | 负责人版本树门通过 | `15 passed` | 0 |
| package-read / confirm / revision-preflight / idempotency | 既有链路无回归 | `19 + 30 + 26 + 32 passed` | 0 |
| 严格应用与Node配置typecheck | 0类型错误 | 两段均无输出错误 | 0 |
| `vite build --outDir ../qa/build-test-fe-version-tree-20260803` | QA隔离构建成功 | `998 modules transformed`，60文件，聚合SHA `7D7BB2592F94B5168F4E9E0EAEACCA443AA7550A88EF93A0CC4C89E5E61314F3` | 0 |

独立入口首轮因错误要求View源码含`compliance_blocked`字面量而停止；页面实际使用通用`item.package.status`原样显示状态。QA将断言修正为通用状态绑定后全量重跑通过；该首轮失败不属于产品缺陷。

## 契约与状态核对

- 四账号按真实target顺序排列；父子深度、版本、rewrite类型及blocked状态原样保留。
- 重复包、缺父、循环、跨target、跨identity、跨task、反向版本、多个根及分页不完整统一抛`PackageContractError`并停止展示。
- 列表节点保持任务级`citation_state=not_loaded`、`citations=null`、`actual_citation_count=null`，未把详情citation冒充列表事实。
- 请求令牌同时绑定revision、账号和task；换号、换task、更新请求及reset均拒绝迟到响应。
- 401/403清空旧树和详情；无响应弱网保留最近一次安全只读树；恢复后可重试。partial仅显示真实返回账号，blocked状态可见且不推断未返回节点。

## 375/390/428

结构化证据见`qa/fe_package_version_tree_measurements.json`，截图为`qa/fe-package-version-tree-{375,390,428}.png`。

| 宽度 | document/body/main scroll/client | 业务溢出 | 业务fixed | 账号选择 | 版本行 | 重试/刷新 |
|---|---|---:|---:|---:|---:|---:|
| 375 | 375/375 | 0 | 0 | 44px | 61.11px | 44/44px |
| 390 | 390/390 | 0 | 0 | 44px | 61.11px | 44/44px |
| 428 | 428/428 | 0 | 0 | 44px | 61.11px | 44/44px |

375/390下原生select的超长测试标签内部宽度大于控件，但控件和所有业务区块均位于视口内，document/body/main无横向滚动；该事实作为原生选择器可读性风险保留，不构成本门“页面无横向溢出”失败。应用内浏览器的`codex-browser-sidebar-comments-root`是pointer-events为none的测量覆盖层，已从业务fixed计数排除。临时127.0.0.1预览标签和PID 24752均已关闭。
