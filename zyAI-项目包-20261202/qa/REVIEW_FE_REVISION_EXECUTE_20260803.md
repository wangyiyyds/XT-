# TKT-AI-101-QA / QA-FE-REVISION-EXEC-001 独立复验

## R1 最小复验（最新）

### 当前状态

**APPROVE：三项刷新节点一致性缺口已关闭；loading 状态的 375/390/428、44px、横向溢出、fixed 遮挡和无障碍可见性均有可复核运行证据。**

本结论合并两类证据：本 QA 实际执行的动态反例、必要回归、类型检查和隔离构建，以及项目经理补充执行的只读本地浏览器测量。补充测量明确记为项目经理执行，不冒充本 QA 执行；本 QA 仅只读核验其 JSON、三张截图、摘要与 SHA。

### R1 冻结输入

- `frontend/src/views/content/MatrixDailyTaskView.vue`：`9EE092E97178FE98F3363C1C23FC5EC3CC74ABB7560155D5C862F1BB89BB7B8F`
- `frontend/scripts/test-package-revision-execute.mjs`：`F31D0EE93043BC6E577B279C20A525FC3CE65F7686914FA79E70CA496C6990B7`
- 关联未漂移：types=`CA0EE4EFD74BF6CD112ABB4B710E1AD498B4855E329381BC24E13085333711C6`；API=`CCBF8C3D5E6FF6473820E05D874149DA83D799D88C5293F1760DDEC7DC8AC923`；pnpm-lock=`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`。

### R1 实际执行

| 命令 | 预期 | 实际 |
|---|---|---:|
| `node qa/test_fe_revision_execute_gate.mjs` | 三项错配0成功、loading语义及既有反向门通过 | exit 0，45 passed |
| `node frontend/scripts/test-package-revision-execute.mjs` | R1负责人专项通过 | exit 0，42 passed |
| `node frontend/scripts/test-revision-preflight.mjs` | 预检回归通过 | exit 0，26 passed |
| `node frontend/scripts/test-package-read.mjs` | 包读取/契约回归通过 | exit 0，19 passed |
| `node frontend/scripts/test-package-version-tree.mjs` | 版本树回归通过 | exit 0，15 passed |
| `node frontend/scripts/test-idempotency-intent.mjs` | 幂等/A-B与引用回归通过 | exit 0，32 passed |
| `frontend/node_modules/.bin/vue-tsc.cmd -b --pretty false` | 严格类型检查无诊断 | exit 0，无诊断 |
| `frontend/node_modules/.bin/vite.cmd build --outDir <系统临时目录> --emptyOutDir` | production build通过 | exit 0，998 modules，9.61s |

独立动态反例已确认 `target_ordinal`、`generation_type`、`confirmed_at` 三项列表错配均进入 `sync_failed`，保持父包 #11、版本树1节点、`clearCalls=0`，即0成功、0子包选中、0清幂等键。pending 同时保持按钮可执行资格，DOM按钮以 loading/disabled 呈现；源码包含 `loading-text="正在生成新版本"`、`role="status"`、`aria-live="polite"` 和“正在生成新版本，请勿重复提交”。

- R1独立测试 SHA256：`5FF7A6DCA6C128B3207D119FCFC060A388D925BA2637439869CF181F1DD42069`
- R1响应式隔离夹具 SHA256：`66B63DAEFAFBA5B47B1F59F3C96088ACDA56D3D99FEC85E023608ED0605DF011`
- 隔离构建：`C:\Users\ADMINI~1\AppData\Local\Temp\qa-fe-revision-exec-r1-build-20260803`，60文件、1,279,357 bytes；按要求保留。
- 项目经理补充测量（本 QA 只读核验）：375/390/428 均为 `documentOverflow=false`、`offViewport=0`、`authoredFixed=0`；按钮可见、禁用且高度 44px；状态可见且 `role=status`、`aria-live=polite`。三张截图中的长指令、loading 按钮、状态和说明文字均完整可见，未见裁切或固定遮挡。
- 补充测量 JSON：`C:\Users\ADMINI~1\AppData\Local\Temp\zhiying-pm-qa-r1-202608030609\revision-loading-measurements.json`，SHA256=`E9B2EB44F2FAF66A6EDFCCB8D5779463F41C8A74E7B63568979489381A0C588D`。
- 补充截图 SHA256：375=`121619772F6CA2D62A28DB61D54058AFE17BCA7C0DDE9166075A201560A53B62`；390=`7BF8B221452EC21BC792A1C699EF70F4753FABBE21B81F662EC50919E7634D85`；428=`E8FF5ACF52BF44FA1BF1EA746C13B2EAC28D3081E9A76F8112FF5FB6894E6039`。
- 补充执行边界：项目经理在同一次工具运行内临时只读提供冻结 R1 fixture 与 production CSS，测量后已复位视口、关闭标签和服务且无残留监听；本 QA 未启动或清理任何服务。
- 未测项：无本门阻断项；本 QA 未自行重复浏览器测量，采用并核验项目经理补充复验证据。
- 边界：未运行后端 E2E；未读取、写入、复制、恢复或删除 `backend/.local/test.db`；未连接生产、真实账号、模型、计费、部署或发布。

### R1 MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / QA-FE-REVISION-EXEC-R1
status: Review
progress: APPROVE；三项动态反例已关闭；独立45、负责人42、相关26+19+15+32、typecheck及998模块隔离build全部exit 0。项目经理补充三宽运行测量已由QA只读核验，375/390/428的溢出、fixed遮挡、44px及无障碍可见性全部满足。
files_touched: qa/test_fe_revision_execute_gate.mjs；qa/REVIEW_FE_REVISION_EXECUTE_20260803.md；qa/evidence/TKT-AI-101-FE-EXEC/revision-execute-responsive-fixture.html
tests_run: 仅上述必要前端门；未运行后端E2E。
evidence: R1测试SHA=5FF7A6DCA6C128B3207D119FCFC060A388D925BA2637439869CF181F1DD42069；fixture SHA=66B63DAEFAFBA5B47B1F59F3C96088ACDA56D3D99FEC85E023608ED0605DF011；补充JSON SHA=E9B2EB44F2FAF66A6EDFCCB8D5779463F41C8A74E7B63568979489381A0C588D；三图SHA已逐一核验；冻结业务SHA及锁不变。
risks_or_blockers: 无本门阻断项。补充浏览器测量由项目经理执行、QA只读核验，执行归属已明确；未运行后端E2E。
decision_needed: 最终唯一APPROVE。
next_action: 提交更新报告及完整SHA后停工，不进入下一门。
```

## R0 结论（历史，已被项目经理接受为 REVISE）

**REVISE（唯一修订项）**

`frontend/src/views/content/MatrixDailyTaskView.vue` 的执行成功路径先严格验证完整子包详情，再刷新版本树；但约第 496—505 行对刷新列表中同一 `id` 子节点的对应检查遗漏 `target_ordinal`、`generation_type`、`confirmed_at`。三项分别错配时，当前实际均仍进入 `succeeded`、选中子包 #12、接纳列表并清除幂等意图。

期望：任一共享事实与已验证完整子包不一致时不得成功、不得接纳/选中该列表节点、不得清除请求意图；按当前状态机应进入 `sync_failed` 并保留同一键安全重试读取。

唯一最小修订：在现有列表子节点—完整子包对应条件中补齐上述三项相等检查，并在负责人测试加入三个反例。未扩大到其他业务字段或后端范围。

## 冻结版本与环境

- 时间：2026-08-03（Asia/Shanghai）
- 系统：Windows / PowerShell
- Node.js：v24.14.0
- TypeScript（已安装本地依赖）：5.9.3
- Vite（已安装本地依赖）：5.4.21
- `types/contentMarketing.ts`：`CA0EE4EFD74BF6CD112ABB4B710E1AD498B4855E329381BC24E13085333711C6`
- `api/contentMarketing.ts`：`CCBF8C3D5E6FF6473820E05D874149DA83D799D88C5293F1760DDEC7DC8AC923`
- `MatrixDailyTaskView.vue`：`5FF10A65FFE400B82468B32F781CA6F95F793C281A718AB39C089B2DE37FA69E`
- `test-package-revision-execute.mjs`：`A2B58DC6B8C9D1C984CD279DCB01345F93B8381F8714F3CE561D0E3E4FA7FF3B`
- `frontend/package.json`：`6795CF1EF821A5E3DB5912B359D8AF6C84EF4BEF2543514DE75A12060B43C58A`
- `frontend/pnpm-lock.yaml`：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`
- 冻结四文件与依赖锁在测试、类型检查和隔离构建后哈希不变。

## 独立反向门

命令：

```text
node qa/test_fe_revision_execute_gate.mjs
```

预期：严格请求、完整详情、幂等/A-B、pending/迟到响应、HTTP失败及刷新列表对应关系全部 fail-closed，退出码 0。

实际：退出码 1；42 项通过，3 项失败。失败均为同一根因：

1. 列表子节点 `target_ordinal=1`，完整子包为 `0`：仍 `succeeded`、选中 #12、`clearCalls=1`。
2. 列表子节点 `generation_type=original`，完整子包为 `rewrite`：仍 `succeeded`、选中 #12、`clearCalls=1`。
3. 列表子节点 `confirmed_at` 为非空时间，完整子包为 `null`：仍 `succeeded`、选中 #12、`clearCalls=1`。

同一入口内已通过的实际覆盖包括：

- POST 路径、仅 `revision_type/instruction/expected_parent_version` 三字段及 `Idempotency-Key`；伪造身份、正文、引用、发布字段未发送。
- 空请求键网络前拒绝；完整详情的 task/parent/version/target/identity/playbook/rewrite/status/confirmed/citation 错配 fail-closed。
- A/B 请求意图隔离；同账号同指纹稳定重放、异指纹换键。
- pending 无乐观子包、重复点击单请求；未知结果同键重放；account/task/package/intent 迟到响应丢弃。
- 401/403 清场；404/409/422/500/断网不误报成功；完整详情契约错配 0 成功。
- 页面边界文案、执行按钮最小高度 44px 静态门通过。

独立入口 SHA256：`92E6E21C4BD2C86C1A2F894C012E4737B3DB8B56693BC475C970EA7A0868AC28`。

## 负责人及相关回归

以下均为本次实际执行、退出码 0：

| 命令 | 实际 |
|---|---:|
| `node frontend/scripts/test-package-revision-execute.mjs` | 37 passed |
| `node frontend/scripts/test-revision-preflight.mjs` | 26 passed |
| `node frontend/scripts/test-package-read.mjs` | 19 passed |
| `node frontend/scripts/test-idempotency-intent.mjs` | 32 passed |
| `node frontend/scripts/test-package-confirm.mjs` | 30 passed |
| `node frontend/scripts/test-package-version-tree.mjs` | 15 passed |
| `frontend/node_modules/.bin/vue-tsc.cmd -b --pretty false` | exit 0，无诊断 |
| `frontend/node_modules/.bin/vite.cmd build --outDir <系统临时目录> --emptyOutDir` | exit 0，998 modules，built in 9.51s |

隔离构建保留于 `C:\Users\ADMINI~1\AppData\Local\Temp\qa-fe-revision-exec-build-20260803-r1`，60 文件、1,278,936 bytes；按要求未清理。信息性 `pnpm --version` 探测显示全局 pnpm 不在 PATH，未安装或升级依赖，正式门均使用现有本地依赖入口。

## 三宽与未测项

- 已准备隔离、非生产状态夹具 `qa/evidence/TKT-AI-101-FE-EXEC/revision-execute-responsive-fixture.html`，SHA256=`15E4E215046E7D227FE37B51F1A41C51D48A34D7C3049D608B4B5CB0EB5BB118`；包含长指令、loading、成功、未知结果、失败恢复、版本树选中和 44px 操作。
- 内置浏览器安全策略拒绝打开本地 `file://` 页面。依浏览器安全要求未改用 data URL、替代浏览器、原始控制、临时端口或其他绕过方式。
- 因而本轮没有可声明的 375/390/428 运行测量或截图，截图 SHA：**无**。静态夹具和源码检查不冒充三宽运行 PASS。
- 项目经理已接受当前动态契约反例并要求停止非必要扩展；三宽未执行不改变本轮唯一 REVISE，但需在 FE R1 新 SHA 最小复验时完成（如届时具备获批的本地可访问入口）。

## 边界与风险

- 仅新增/修改锁定的 QA 独立测试、报告与本门 evidence；未修改 frontend/backend/design/deploy。
- 未读取、写入、复制、恢复或删除 `backend/.local/test.db`，未运行后端 E2E。
- 未连接外网、生产、PostgreSQL、真实账号、模型/付费、计费、部署、上传或发布。
- 当前风险：刷新列表节点可与完整子包事实矛盾却被标记成功并清除幂等意图；修订前不得放行本门。

## MESSAGE_TO_LEADER

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / QA-FE-REVISION-EXEC-001
status: Review
progress: REVISE；独立动态门复现刷新列表target_ordinal/generation_type/confirmed_at三项错配仍succeeded、选中子包并清除幂等意图。
files_touched: qa/test_fe_revision_execute_gate.mjs；qa/REVIEW_FE_REVISION_EXECUTE_20260803.md；qa/evidence/TKT-AI-101-FE-EXEC/revision-execute-responsive-fixture.html
tests_run: QA独立门42通过/3失败(exit 1)；负责人37+26+19+32+30+15全部exit 0；严格typecheck exit 0；隔离production build 998 modules exit 0。
evidence: 独立测试SHA=92E6E21C4BD2C86C1A2F894C012E4737B3DB8B56693BC475C970EA7A0868AC28；四份冻结SHA和pnpm锁不变；系统临时构建保留。
risks_or_blockers: 三宽file://被浏览器安全策略阻止，未生成截图/运行测量且未伪报PASS；核心阻塞为三项列表事实漏校验。
decision_needed: 唯一REVISE——FE在现有列表子节点对应条件补target_ordinal、generation_type、confirmed_at三项对照并提交R1冻结SHA。
next_action: 报告提交后释放当前QA报告锁并暂停；等待FE R1新SHA后只做最小反向复验，不重复后端E2E。
```
