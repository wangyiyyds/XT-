# TKT-AI-101-QA — FE任务门独立复验

- 日期：2026-08-01（Asia/Shanghai）
- 唯一结论：`REVISE`
- 范围：冻结6文件只读检查；仅新增QA静态反向入口和本记录。
- 未执行：业务源码修改、build、部署、生产连接、真实模型或真实平台。

## 冻结证据

| 文件 | SHA256 |
|---|---|
| `frontend/src/api/contentMarketing.ts` | `B8A2097B1309DB6D868D0D983AAA09E07EDC9DC2206790620440E5A8EC6E79B5` |
| `frontend/src/stores/contentMarketing.ts` | `195391DA673D89AD648C015D6AB0A90121D0BDA7DAA99842BB98893EB3194E88` |
| `frontend/src/types/contentMarketing.ts` | `600CCFA43FB9416C0836BBCE273F9AAAC222F95ACB9053983312821F0557A6A3` |
| `frontend/src/views/content/MatrixDailyCreateView.vue` | `7DB29929BDC515E1EC1978EA6C77C560C9E5607386B589014E8DCD9E21A91CBE` |
| `frontend/src/views/content/MatrixDailyTaskView.vue` | `125F1C6886694A42DBBDECBBCBEBF420DE5227E4240F4B45B2192CDE82BB8F69` |
| `frontend/src/router/index.ts` | `1A2CFC48F704C096D5EB84FD7EA24A9E88AC541D0F9B1F52E942F7EEBB147FD7` |

独立入口：`qa/test_fe_task_gate_static.py`，SHA256=`A5F604E6DCEC619A4C97FE9830474DBBD69188425B353A5D00A580B70A3E4C24`。

## 已接受事实

- API真实接入`POST /tasks`、`GET /tasks/{id}`、`POST /queue`和`POST /retry`，三个写动作携带`Idempotency-Key`。
- store对401/403返回`forbidden + data:null`，清除旧代理任务；普通弱网失败保留同task旧数据。
- `taskRequest`代次抑制陈旧GET响应，`acceptTask`会使在途GET失效。
- create只允许创建草稿后的draft排队；任务页只对draft显示queue，只对failed/partial显示retry；弱网旧数据显示时禁用状态动作。
- 知识库`knowledge_snapshots.revision`和`citations/actual_citation_count`类型分离，且结果能力明确标为`BLOCKED_BY_GATE`。
- 静态响应式守卫存在：页面限宽、`overflow-x:clip`、窄屏单列动作；typecheck退出0。

## 必须修订

### FE-R1 未产生引用被显示成确定的“0条”

- `MatrixDailyCreateView.vue:211`无条件渲染`真实引用 {{ actual_citation_count }} 条`。
- `MatrixDailyTaskView.vue:73`无条件渲染`实际引用：{{ actual_citation_count }} 条`。
- 同两页又明确声明Worker结果、内容包和真实引用接口尚未开放。当前后端任务占位`actual_citation_count=0`只能表示尚未生成/未返回，不能证明生成完成后的真实引用数为0。
- 修订要求：在内容包/引用事实尚未形成时显示“尚未产生/待生成结果返回”，只有服务端明确返回已生成内容包及完整引用事实后才能显示0条或具体数量；知识库revision快照继续单独展示。

### FE-R2 未知网络结果的幂等意图不能跨页面重载恢复

- 创建页`createAttempt/queueAttempt`仅为组件内存变量（21—22行），任务页`actionAttempt`同样仅为组件内存变量（16行）。
- 同组件存活期间可复用key；但离开页面、浏览器刷新或进程恢复后变量丢失，再次操作会由`crypto.randomUUID()`生成新key。
- 对“请求已到服务端但响应未知”的create/queue/retry，这会把原意图变成新请求，不能可靠取回同一幂等结果。
- 修订要求：按已认证代理、动作、资源/请求指纹保存最小待确认意图；重载后同一语义必须复用原key，确认成功后精确清除。账号切换不得复用其他代理意图，语义改变必须生成新key；旧请求迟到不得清新意图。

## 三宽证据

当前6文件具备静态防溢出规则，但未发现与本冻结版本绑定的375/390/428真实运行截图或原始测量。本门不能把既有设计原型截图或先前失败态口头记录冒充当前create/task真实接口页面证据。修订后需补三宽运行证据，并覆盖长brief、长知识库名、failed/partial、弱网旧任务和恢复动作≥44px。

## 执行结果

- 独立静态门：`6 passed`；这些测试用于冻结已接受边界并可复验地证明两个现状缺口，不表示产品门通过。
- `pnpm run typecheck`：退出0。
- Ponytail：两项修订均应复用现有API、Pinia和浏览器存储能力；不需要新请求层、状态框架或复杂抽象。
