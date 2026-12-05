# TKT-AI-101-QA｜FE revision-preflight R2独立复核

## 唯一结论：APPROVE

本结论只批准前端只读改稿预检接线和本次三宽呈现。页面没有把预检冒充为保存、排队、生成或已创建子版本；不批准真正改稿、模型调用、计费、部署或发布。

## 冻结现场

- `frontend/src/types/contentMarketing.ts`：`570148A4A15FC39D041601616EE4A6B51721E7277B324C00A6475437169A3AF4`
- `frontend/src/api/contentMarketing.ts`：`FDFEC2EA31CBF32C61EA512EC085163B04C7212424E3242CF5074F784D4B7D2E`
- `frontend/src/views/content/MatrixDailyTaskView.vue`：`1BAE2AE677BDBFAF1FE18FF30CB7E1D70FCE517F0CA37A389D894A23761B350D`
- `frontend/scripts/test-revision-preflight.mjs`：`20B48DF66AC12C05C2A43156B95C06E35266C18DC12369039BE17B37F7052C1B`
- `frontend/pnpm-lock.yaml`：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`

复验前后五份SHA均精确匹配，frontend/backend未修改。

## 契约与状态复核

- 固定响应：严格要求`validation_state=preflight_passed`、`persisted/queued/generated=false`、`child_package_id=null`、`generation_type=rewrite`和`proposed_status=draft`。
- 额外字段及`parent_package_id/task_id/matrix_identity_version_id/playbook_version_id/revision_type/instruction`回显错配全部抛`RevisionPreflightContractError`并停止展示。
- HTTP 403映射为`forbidden`，同时清空改稿指令和旧成功摘要；QA独立状态入口验证结果为零旧指令、`data=null`。
- 404/409/422分别映射`not_found/conflict/invalid`并清空旧摘要；保留输入用于用户修正或重新读取。
- 无HTTP状态的弱网映射`weak`，保留原输入和上次只读摘要；500映射`failed`并清空旧摘要。
- 重复预检对同一冻结响应返回同一只读事实，不产生child或任何保存/排队/生成语义。
- 禁止成功副作用文案扫描为0命中；边界文案三处明确为“不会保存、排队或生成内容”和“尚未创建子版本”。

## 执行证据

- 环境：Windows PowerShell；Node.js v24.14.0；Vite 5.4.21；项目既有`frontend/node_modules`，未安装或下载依赖。
- `node frontend/scripts/test-revision-preflight.mjs`：`26 passed`。
- `node frontend/scripts/test-package-read.mjs`：`19 passed`。
- `node frontend/scripts/test-idempotency-intent.mjs`：`32 passed`。
- `node qa/test_fe_revision_preflight_state.mjs`：`6 passed`，独立覆盖403/404/409/422/500/弱网的旧指令与旧摘要处理。
- 非增量严格类型检查：应用与Vite配置两部分均exit 0；未写前端tsbuildinfo。
- 隔离生产构建：Vite 5.4.21，`998 modules transformed`，exit 0；输出仅在`qa/build-fe-revision-preflight-r2`。

## 375/390/428浏览器测量

现有旧截图不用于放行本次新区块。QA使用冻结构建生成的真实`MatrixDailyTaskView`组件CSS、与组件一致的revision-preflight DOM和超长连续文字，在同源iframe原生布局视口中重新测量：

| 宽度 | document scroll/client | main scroll/client | 区块 scroll/client | 可见越界/内部溢出/固定底栏 | 控件高度 |
|---|---|---|---|---|---|
| 375 | 375/375 | 375/375 | 315/315 | 0/0/0 | select 44、textarea 104、button 44 |
| 390 | 390/390 | 390/390 | 330/330 | 0/0/0 | select 44、textarea 104、button 44 |
| 428 | 428/428 | 428/428 | 368/368 | 0/0/0 | select 44、textarea 104、button 44 |

三宽的边界说明和成功摘要均可见，最小交互高度44px。原始数值见`qa/fe_revision_preflight_measurements.json`；复现入口为`qa/fe_revision_preflight_responsive_runner.html`。

## 环境差异与边界

- 当前PowerShell PATH未注册`pnpm`命令；改用同一已安装依赖树中的直接二进制运行类型检查和Vite构建，未下载依赖。首次未执行的`pnpm`尝试不计入通过证据。
- 浏览器全局viewport覆盖在当前实例中未可靠切换，因此作废相关读数；最终结论只使用三个同源iframe中分别精确为375/390/428的有效原生布局视口数据。
- 未部署、未连接生产、未调用模型、未发布；本地回环QA服务器验收后停止。

