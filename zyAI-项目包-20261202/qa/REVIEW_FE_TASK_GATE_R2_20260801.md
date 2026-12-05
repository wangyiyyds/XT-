# TKT-AI-101-QA — FE-TASK-GATE-R2独立复验

- 日期：2026-08-01（Asia/Shanghai）
- 唯一结论：`REVISE`
- 范围：frontend只读；仅在qa新增存储异常反例与本证据。
- 排除：未修改业务源码，未接Worker、内容包、真实模型或发布。

## 冻结证据

| 文件 | SHA256 |
|---|---|
| `frontend/src/utils/idempotencyIntent.ts` | `132EAA639382208D1E8E3082387306C8599D65FC0EC82CD35CCE6F26394588A4` |
| `frontend/scripts/test-idempotency-intent.mjs` | `460774B4CB52C226FEBB924F39F8AAC056D8B9458C929B9526402BEC3B6AE96D` |
| `frontend/src/views/content/MatrixDailyCreateView.vue` | `B9198458D401F081A7112D003BFEC5FC0823FBD63D309AAB5ADDDA3FB20F5755` |
| `frontend/src/views/content/MatrixDailyTaskView.vue` | `3AA2555CCBDE2DDCB15F48E7B1C79E60817A5E07BDDB335D888245A4E45402B2` |
| `frontend/src/api/contentMarketing.ts` | `B8A2097B1309DB6D868D0D983AAA09E07EDC9DC2206790620440E5A8EC6E79B5` |
| `frontend/src/stores/contentMarketing.ts` | `195391DA673D89AD648C015D6AB0A90121D0BDA7DAA99842BB98893EB3194E88` |
| `frontend/src/types/contentMarketing.ts` | `600CCFA43FB9416C0836BBCE273F9AAAC222F95ACB9053983312821F0557A6A3` |
| `frontend/src/router/index.ts` | `1A2CFC48F704C096D5EB84FD7EA24A9E88AC541D0F9B1F52E942F7EEBB147FD7` |

独立失败反例：`qa/test_fe_task_r2_storage_fail_safe.mjs`，SHA256=`5C33454F7659F1A513ACECF224539B3C1AC47C599F3247BE165556E7637F486D`。

## 已通过部分

1. 引用事实修订正确：创建页显示“实际引用尚未产生”，任务页显示“本次未返回引用明细”；不再把占位`actual_citation_count=0`显示为真实0条。
2. 正常存储路径按`auth.user.id + action + fingerprint`分区；同账号同语义复用key，语义变化换key，成功只精确清除当前fingerprint+key。
3. A迟到成功/失败在写store、toast和清意图前检查当前`auth.user.id`，不写B页面、不清B意图；意图存储不包含Token。
4. 负责人动态测试输出`idempotency/citation checks: 9 passed`。
5. `pnpm run typecheck`退出0；`pnpm run build`退出0，Vite转换997 modules并生成production前端dist。本构建仅为本地验收，未部署。

## 唯一退回项：FE-R2-STORAGE-FAILSAFE

`idempotencyIntent.ts:14-19`中的`readIntents()`把以下两类情况都静默转换为`{}`：

- sessionStorage内容存在但JSON损坏；
- `sessionStorage.getItem()`抛出异常。

随后`getIdempotencyIntent()`会生成新UUID，并在`setItem()`仍可用时覆盖原槽。若旧请求已经到达服务端但响应未知，新键会把同一用户意图变成第二次请求，违背未知结果必须复用原键或安全停止的要求。

QA反例把存储设为损坏JSON、但允许写入，期望调用fail-closed；实际没有抛错并生成新键，Node退出1：

`AssertionError: Missing expected exception: 损坏的未知意图必须fail-closed，不能生成新键继续请求`

## 最小修订要求

- 区分“key确实不存在”和“读取/解析失败”。只有确实不存在时才能创建新意图。
- 读取异常或JSON损坏必须fail-closed：不得生成新UUID、不得覆盖原槽、不得发create/queue/retry请求，并向当前账号显示可恢复的本地存储错误。
- `setItem/removeItem`异常同样不得误报成功或清错；服务器响应已到但本地清理失败时继续保留/复用原key，不以新key重试。
- 补动态反例：损坏JSON、getItem抛错、setItem抛错、removeItem抛错；验证不串号、不生成第二key、不清B或新意图。
- 保持现有账号校验、引用文案和API边界，其余实现不重做。

Ponytail边界：在现有工具中返回显式读取结果或抛稳定本地错误即可；无需新增存储框架、依赖或请求层。
