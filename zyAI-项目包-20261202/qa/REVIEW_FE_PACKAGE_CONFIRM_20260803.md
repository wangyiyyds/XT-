# TKT-AI-101-QA / FE人工确认接线独立复验

## 结论

**APPROVE**。

本结论只放行冻结候选的前端人工确认最小接线：严格空`{}`请求、开放条件、服务端事实更新、单pending、迟到/切号隔离、失败恢复、确认后预检解锁、既有回归、类型检查、隔离构建及375/390/428响应式。它不放行真实改稿生成、模型、计费、部署、生产连接或发布。

## 范围与环境

- 写入边界：仅`ai-content-marketing-platform/qa`；frontend/backend只读。
- 环境：Windows PowerShell；Node.js `v24.14.0`；Vite `5.4.21`；复用现有`frontend/node_modules`，未安装或下载依赖。
- 构建输出：仅`qa/build-fe-package-confirm`。
- 本地浏览器边界：智营程序员5的`file://`及首轮`127.0.0.1`导航被本地验收工具权限门阻塞后停止重复尝试；项目经理按审批矩阵接管同一fixture测量。三宽读数在本报告中明确标为项目经理补充复验证据，不冒充QA执行。项目经理确认临时服务和标签页均已关闭。

## 冻结版本

| 文件 | SHA256 | 实际 |
|---|---|---|
| `frontend/src/types/contentMarketing.ts` | `B5B5D25CBF2580C998DDB44FFE0CD88F10DC56B7A1D6A2B0B5BEED3DDC89F2BF` | 精确匹配 |
| `frontend/src/api/contentMarketing.ts` | `790AE60F5E0AB6D7E770506BC37A2695FC107F480E8CAD5251525C0AF637C659` | 精确匹配 |
| `frontend/src/views/content/MatrixDailyTaskView.vue` | `7F70E9DD251CFB2BE143BE1C827F1B9A7ABD5281518A2EFCEE415C204F4C146F` | 精确匹配 |
| `frontend/scripts/test-package-confirm.mjs` | `5C50311CAE7B5ADDB0C25D26492DF5AB4A53A6BCB9D98A47197C7E0F76359E09` | 精确匹配 |
| `frontend/pnpm-lock.yaml` | `1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C` | 精确匹配、未变 |

QA新增入口SHA：

- `qa/test_fe_package_confirm_gate.mjs`：`9A8C6355E13F025187DE69E5024E00D58CB59F59C5A535F5F26AFBF2E7E46722`
- `qa/fe_package_confirm_responsive_fixture.html`：`F37E5FE89D4A5B08B01906494CA3AE16071EA2FCD5FE5BB6FF988339A278296F`
- `qa/fe_package_confirm_responsive_runner.html`：`E311A5C4E65281D12BD57EAD7183D6ACEE388CFB1D14F7C7759496590B6F14A9`
- 冻结构建组件CSS：`71531E00986FF3B8B444E2DF324F97D96D2A7CF934105F7969D9ECD4511FEFDE`

## 契约与状态复核

| 验收点 | 预期 | 实际 |
|---|---|---|
| 请求体 | `POST /tasks/{task}/packages/{package}/confirm`只发送严格空`{}`，不带身份、状态、时间或幂等字段 | 动态复核请求参数为唯一空对象，禁止字段0个 |
| 开放条件 | 仅`partial/succeeded`任务、`succeeded` target、`ready_for_review`且`confirmed_at=null` | 允许2组；draft/queued/running/failed/cancelled、非成功target、confirmed/compliance_blocked均拒绝 |
| 无乐观更新/单pending | 响应前详情与列表不得变；重复点击只有1个请求 | 负责人动态用例及QA源码反例通过 |
| 完整服务端事实 | 仅严格解析、同task/package、身份快照一致、citation计数一致、`status=confirmed`且有服务端时间的完整详情可写入 | 错task、错package、身份错配、缺详情、citation错配、非confirmed、缺时间全部拒绝 |
| 迟到响应 | A/B切号、task变化、package变化后旧响应不得写入 | 请求gate与负责人三组动态迟到反例通过 |
| 401/403 | 清空授权列表、详情、旧预检输入与摘要 | 两状态动态用例通过 |
| 404/409/422/500/弱网 | 零成功事实；保留只读包（401/403除外）；弱网可安全重试 | 负责人404/409/422/弱网与QA独立500/弱网动态反例通过 |
| 重读恢复 | 旧确认错误清除，重新读取服务端事实 | 动态用例通过 |
| confirmed后 | 人工确认按钮消失；服务端时间显示；满足target/task条件后预检开放 | 状态计算、模板与三宽补充复验一致 |
| 禁止虚假成功文案 | 未收到严格成功详情前不得显示“确认成功/完成”等文案 | 指定扫描0命中 |

## 命令与结果

| 命令 | 预期 | 实际 |
|---|---|---|
| `node frontend/scripts/test-package-confirm.mjs` | 30项全过 | `30 passed`，exit 0 |
| `node frontend/scripts/test-revision-preflight.mjs` | 26项全过 | `26 passed`，exit 0 |
| `node frontend/scripts/test-package-read.mjs` | 19项全过 | `19 passed`，exit 0 |
| `node frontend/scripts/test-idempotency-intent.mjs` | 32项全过 | `32 passed`，exit 0 |
| `node qa/test_fe_package_confirm_gate.mjs` | 独立契约/状态反例全过 | `31 passed`，exit 0；项目经理另行独立复跑同为31 passed |
| `vue-tsc --project frontend/tsconfig.app.json --noEmit --incremental false` | 严格应用类型检查0错、0前端写入 | exit 0 |
| `tsc --project frontend/tsconfig.node.json --noEmit --incremental false` | Vite配置类型检查0错、0前端写入 | exit 0 |
| `vite build --outDir ../qa/build-fe-package-confirm --emptyOutDir` | 隔离生产构建通过 | `998 modules transformed`，exit 0 |
| 禁止虚假成功文案扫描 | 0命中 | 0命中 |

## 375/390/428补充复验证据

来源：项目经理在`127.0.0.1:4176`读取本门QA runner；详细来源边界和结构化值见`qa/fe_package_confirm_measurements.json`。

| 宽度 | document/body/main | 横向溢出 | ready确认按钮 | confirmed确认按钮 | confirmed预检 | 固定元素 |
|---|---|---|---|---|---|---|
| 375 | scrollWidth == clientWidth | false | 可见，44px | 0个 | 可见 | 0 |
| 390 | scrollWidth == clientWidth | false | 可见，44px | 0个 | 可见 | 0 |
| 428 | scrollWidth == clientWidth | false | 可见，44px | 0个 | 可见 | 0 |

375px主容器边界矩形仅有亚像素比较误差；document/body/main的scrollWidth均等于clientWidth，ready与confirmed业务区块均在视口内，因此不判为产品溢出。

## 风险与边界

- 无阻塞性缺陷。浏览器首次本地导航失败是本地验收工具权限问题，已由项目经理在获批的同源本地预览完成等价只读测量，不记为产品缺陷。
- frontend/backend及锁文件未修改；QA隔离构建不作为业务源码或发布物。
- 未部署、未连接生产、未调用模型、未计费、未发布。

## MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / FE人工确认接线独立复验
status: Review
decision: APPROVE
progress: 冻结候选的严格空请求、开放条件、服务端事实更新、单pending、迟到隔离、失败恢复、确认后预检解锁、三宽与回归门均通过。
files_touched: 仅qa/test_fe_package_confirm_gate.mjs、qa/fe_package_confirm_responsive_fixture.html、qa/fe_package_confirm_responsive_runner.html、qa/fe_package_confirm_measurements.json、qa/REVIEW_FE_PACKAGE_CONFIRM_20260803.md、qa/README.md、qa/TRACEABILITY_MATRIX.md及qa隔离构建输出。
tests_run: 30+26+19+32 passed；QA 31 passed；严格typecheck两段exit 0；Vite 998 modules exit 0；三宽补充测量全绿。
evidence: 五份冻结SHA精确匹配；锁哈希未变；qa/REVIEW_FE_PACKAGE_CONFIRM_20260803.md；qa/fe_package_confirm_measurements.json。
risks_or_blockers: 无阻塞；首次本地浏览器权限门由项目经理接管完成等价测量，来源已明确。
decision_needed: 请项目经理核验后收口本门。
next_action: 保留QA锁，等待下一条明确Ticket；不得扩展到生产、模型、计费、部署或发布。
```
