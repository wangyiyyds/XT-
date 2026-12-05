# TKT-AI-101-QA / QA-FE-SCRIPT-HANDOFF-R1 独立复验

## 唯一结论

**APPROVE**。R1冻结候选关闭了确定性失败恢复缺口：在仍保留服务端 `confirmed` 包快照时，404、409、422 均使主 POST 资格为 false，第二次提交不会新增请求；三种状态只暴露同一个“重新读取”动作，该动作先清空旧 handoff 失败态，再读取当前包详情。原严格13字段、A/B账号隔离、同键重试、两态路由、迟到响应、44px和零外部副作用未回退。

## 冻结输入

| 文件 | SHA256 | 结果 |
|---|---|---|
| `frontend/src/types/contentMarketing.ts` | `B3BC182984136D97DAA88F254E41134AE18057D0859E7E148A7E29FDD9B80442` | 与冻结值一致 |
| `frontend/src/api/contentMarketing.ts` | `69FF186B47208C80B781C8AD74044F0842FB40BEBDAFE303D789DD994241C488` | 与冻结值一致 |
| `frontend/src/views/content/MatrixDailyTaskView.vue` | `F016353DDD6F78754491C8C678B8F407DF0DBA8E2E66E404111F0651CAECDA26` | R1冻结值一致 |
| `frontend/scripts/test-script-draft-handoff.mjs` | `3B336DE62F506BD1D4D13F0A10A6E910B3352551E8E1AE74560D0DA807DF1936` | R1冻结值一致 |
| `frontend/package.json` | `6795CF1EF821A5E3DB5912B359D8AF6C84EF4BEF2543514DE75A12060B43C58A` | 未漂移 |
| `frontend/pnpm-lock.yaml` | `1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C` | 未漂移 |
| `frontend/src/router/index.ts` | `1A2CFC48F704C096D5EB84FD7EA24A9E88AC541D0F9B1F52E942F7EEBB147FD7` | 未漂移 |

## 独立反向验收

独立入口：`qa/test_fe_script_handoff_gate.mjs`，SHA256=`7E0C5F79132124D5A2CDA749FEB5300096458C8DB4BED9E0CFEFB730A35F62FE`。

- R1最小反例：404、409、422在confirmed旧快照下分别执行一次失败请求后，再次调用主提交函数，`postCalls`均保持1、路由0、成功数据0。
- 唯一恢复：`reloadScriptHandoffPackage()`实测调用序列为 `reset` → `load(当前packageId, handoff=idle)`；页面三种确定性失败均绑定此函数，绑定数恰好3。
- 资格门：`not_found`、`conflict`、`invalid`均使 `canHandoffScript=false`；loading仍保留禁用按钮与可感知状态。
- 严格契约：仅13字段；缺失/额外身份、发布字段、任务/包/版本/topic/identity错配及伪造副作用事实全部fail-closed。
- A/B与幂等：账号使用不同会话槽和请求键；同账号同指纹稳定重放，弱网/5xx使用同一键；401/403清授权内容。
- 路由：draft只进入`/edit`，confirmed只进入`/video`；契约错配、404/409/422、401/403、弱网/5xx和迟到account/task/package/version/topic/identity响应均零伪成功。
- 副作用：请求只有严格空体与`Idempotency-Key`；未触发VideoTask、模型、计费、队列、发布或部署路径。
- 结果：`70 passed`，exit 0。旧QA入口首次适配R1时因新增`scriptHandoff`资格依赖而在测试夹具内报`ReferenceError`；仅补齐真实响应状态夹具和四个R1反例后转绿，未改业务源码。

## 必要回归与构建

| 入口 | 实际结果 |
|---|---|
| `node frontend/scripts/test-script-draft-handoff.mjs` | 88 passed，exit 0 |
| `node frontend/scripts/test-idempotency-intent.mjs` | 32 passed，exit 0 |
| `node frontend/scripts/test-package-revision-execute.mjs` | 42 passed，exit 0 |
| `node frontend/scripts/test-package-confirm.mjs` | 30 passed，exit 0 |
| `node frontend/scripts/test-revision-preflight.mjs` | 26 passed，exit 0 |
| `node frontend/scripts/test-package-read.mjs` | 19 passed，exit 0 |
| `node frontend/scripts/test-package-version-tree.mjs` | 15 passed，exit 0 |
| `node .corepack/v1/pnpm/11.17.0/bin/pnpm.cjs run typecheck` | exit 0 |
| `node frontend/node_modules/vite/bin/vite.js build --outDir <系统临时目录>` | 998 modules transformed，exit 0 |

构建环境：Windows、Node `v24.14.0`、pnpm `11.17.0`、Vite `5.4.21`。隔离产物保留在 `C:/Users/ADMINI~1/AppData/Local/Temp/zhiying-qa-fe-script-handoff-r1-build-005e7e9c2af54c178afa2641b1bc8732`，60个文件、1,287,831字节，未部署或上传。

入口异常如实记录：终端PATH中无裸`pnpm`，该尝试未启动typecheck；随后项目缓存pnpm成功完成typecheck。`pnpm exec vite`未解析本地Vite且未生成构建目录；改用同一已安装Vite官方入口后构建通过。两项均为命令入口问题，不是产品失败，未安装或升级依赖。

## 375 / 390 / 428 证据

R1响应式证据为项目经理已验证的隔离production CSS fixture；QA本轮独立核验文件SHA、JSON内容并逐张目视检查，不冒充新鲜浏览器执行。

- JSON SHA256=`981CBE137AEC340117911A3F4561105A573D10A3488BFF27BD21BE2DC3EDF85C`。
- 375/404截图 SHA256=`1D7D5FDA67D296692F2CF6EC587F6E9E94FEFF383AA321D89DED972E58C9292C`。
- 390/409截图 SHA256=`14BFA2AE5659B0F53C4439BE81711C1F12A086773577E97C28562B6590E60B36`。
- 428/422截图 SHA256=`301680F70AAA1DE4A58BA8F46B4CF13C7A1BACF693EE2E078BC84C13E7545BC4`。
- 三宽均为document/body `scrollWidth == clientWidth`、`outside=[]`、`fixed=[]`、主POST按钮0、总按钮1；唯一“重新读取”按钮可见且高44px，错误文字完整。
- 旧门loading/weak证据仍保留且来源明确；独立动态门和生产CSS构建确认相关class、禁用、`role=status`、`aria-live=polite`与44px规则未回退。

## 隔离、未测项与风险

- 未读取、写入、复制或恢复`backend/.local/test.db`；未连接认证后端、真实账号、PostgreSQL或生产。
- 未调用模型/付费服务，未计费、排队、部署、上传或发布。
- 未执行真实认证账号端到端浏览器链路；这是本门明确禁止范围。三宽运行证据来自项目经理已验证的本地隔离fixture并清楚标注归属。
- Vite报告既有“同一模块同时静态/动态导入”和临时outDir不自动清空警告；构建成功且不影响本门结论，临时目录按约束保留。

## 证据清单

- `qa/evidence/TKT-AI-101-FE-SCRIPT-HANDOFF/manifest.json`，SHA256=`7EF6AD5080BB66F2C1D3797EF088AFD4892F1DD151DE5EDE71349E743FE636D7`。
- manifest可解析，记录冻结SHA、独立入口、回归、构建、三宽证据归属及隔离边界。

下一步：项目经理核验报告、入口和manifest后释放QA锁；本门无实现修订项。
