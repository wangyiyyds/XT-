# FE-TASK-GATE-R3-FINAL 独立复验

## 唯一结论：REVISE

冻结证据：

- `frontend/src/utils/idempotencyIntent.ts` SHA256 `F25B910A23D69F71B83DFB0C77BEB45F75450B802B613A28605AA8C1982AB54D`
- `frontend/scripts/test-idempotency-intent.mjs` SHA256 `70AC3CFA519C5AC94CE15848796529B6A3DDCA159FC056DC7751661F0BE68BF5`

可复验的唯一缺口：当真实key为`null`时，当前实现先写入probe `{}`，再写包含UUID的真实意图。若probe成功而第二次较大JSON因容量/配额失败，首次调用确实0网络，但存储遗留可正常解析的`{}`。刷新后存储恢复可写时，该`{}`被当作真实空槽，生成新幂等键并允许未知请求发出，破坏fail-closed。

最小反例：`node qa/test_fe_task_r3_storage_atomicity.mjs`，退出1，失败断言为“未知请求后的空probe标记必须继续fail-closed”；首次失败阶段网络计数为0，第二次刷新路径却未抛`IdempotencyStorageError`。

其余证据：

- 原动态脚本：`idempotency/citation checks: 25 passed`，退出0；覆盖损坏JSON、读取异常、结构异常、写入异常、正常首次持久化后请求、复用、语义换键、A/B与引用事实。
- `pnpm run typecheck`：退出0。
- production Vite build：997 modules，退出0。
- `clear()`捕获清理异常并返回false，调用页面的成功响应事实不因清理失败被改写；本轮未发现误清其他账号意图。

```text
MESSAGE_TO_LEADER
ticket_id: TKT-AI-101-QA / FE-TASK-GATE-R3-FINAL
status: Review
progress: 完成最新storage fail-safe只读复验；唯一结论REVISE。
files_touched: qa/test_fe_task_r3_storage_atomicity.mjs; qa/REVIEW_FE_TASK_GATE_R3_20260801.md; qa/TRACEABILITY_MATRIX.md; qa/NEXT_MINIMAL_REVIEW_20260801.md
tests_run: 原动态25项PASS；新增probe成功/大JSON失败反例FAIL；typecheck PASS；production build 997 modules PASS。
evidence: 首次失败0网络，但遗留{}在刷新后被当作首次空槽，产生新键并放行未知请求。
risks_or_blockers: 未知结果可能被重复提交；不得放行FE TASK门。
decision_needed: REVISE。
next_action: 用单次可验证的真实意图持久化或不可与真实空槽混淆的失败标记消除窗口，并只复跑本反例。
```
