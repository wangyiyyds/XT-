# TKT-AI-101-FE PACKAGE-READ 独立复核

## 唯一结论：REVISE

唯一缺陷：`frontend/src/utils/packageRead.ts`分别解析包节点的`matrix_identity_version_id`与`identity.matrix_identity_version_id`，但未校验两者相等。损坏或串包响应可把节点身份版本5与嵌套身份快照版本6组合后成功解析并展示错误身份，违反A/B身份隔离与损坏响应fail-closed。

### 最小复现

- 入口：`node qa/test_fe_package_read_identity_mismatch.mjs`
- 步骤：向`parsePackageListResponse`传入task 7/package 11；节点`matrix_identity_version_id=5`，嵌套身份快照`matrix_identity_version_id=6`，其余字段合法。
- 期望：抛出`PackageContractError`，不进入列表状态、不显示身份。
- 实际：未抛异常；断言报`Missing expected exception: mismatched identity snapshot must fail closed`，exit 1。
- 最小修订：在共享节点解析边界校验两处身份版本ID相等，并把本反例加入负责人`test-package-read.mjs`；不得仅在页面层隐藏文案。

## 已接受证据

- QA预置入口此前2个预期失败均关闭：`qa/test_fe_package_read_gate.py`为`2 passed`。
- `frontend/scripts/test-package-read.mjs`：18 passed；损坏citation、task/package错配、自环父包、不可能total、401/403/404映射、A/B与迟到响应门均按现有用例通过。
- `frontend/scripts/test-idempotency-intent.mjs`：32 passed。
- `vue-tsc -b --pretty false`：exit 0。
- 隔离构建：Vite 5.4.21，998 modules transformed，exit 0；输出在系统临时目录，未写前端构建目录。
- task类型保持`citation_state="not_loaded"`、`citations=null`、`actual_citation_count=null`；列表解析节点也强制未加载，只有详情允许`loaded`与真实citation计数。
- 375/390/428三张新图及JSON已逐项核对：scroll/client与main scroll/client均无横向溢出；固定正文底部元素0；最小按钮44px。375详情显示1条真实citation，390合规阻止子包显示父包且citation为0，428列表平铺2个版本且详情初始未加载。
- 前端报告记录真实本地A/B认证/API链：跨账号列表/详情404，缺失包404；使用一次性本地SQLite，未使用生产账号或生产库。

## 冻结版本与哈希

- `packageRead.ts`：`EA158A23CD32087598631F01CBFE562132CEAAE181D01B6F3988383F3A1EC73C`
- `contentMarketing.ts` API：`2885A85B4C306038E6745C7D7A4E9764535245A9111305B214D89259A632E29F`
- types：`CE71E4375BABC3AA80ED848CEC92DD3EC6D5E2162AF5D7781518DF63BBD6633C`
- task view：`94D7498A5B9A8E28BD945265BFD17468765AAC7D115F8DDCD3E8195E0C82B036`
- owner test：`B9DACF9223FA02AD80AD944E88EA05575A614FA108692E8DC369F48B2A5BC1B0`
- `pnpm-lock.yaml`：`1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C`

## 边界

未修改业务源码、锁文件或前端证据；未部署、连接生产、调用付费模型或执行真实发布。一次性SQLite只作为本地环境清理风险记录，不是生产数据风险。
