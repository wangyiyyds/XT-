# TKT-AI-101-QA — UI Gate 4 静态独立门

- 日期：2026-08-01（Asia/Shanghai）
- 唯一结论：`APPROVE`
- 范围：`design/prototype/index.html#matrixversions`的可运行设计原型、冻结规范与五张浏览器截图；frontend/backend只读。
- 关键限定：本结论批准设计原型的状态与版本事实表达，不批准或声称真实接口、真实认证、真实弱网请求或正式前端版本页已接入。

## 冻结证据

| 文件 | SHA256 |
|---|---|
| `design/prototype/index.html` | `271561F2350CDEB6DFBA32BE0D62D0A2873C6C28F68F5C47EDBAE2077BB7AFBC` |
| `design/GATE4_VERSION_DIFF_ACCEPTANCE.md` | `908BB79ECBAC1B722775977B5AA501987E04B514C6F9FFCF7A632E65D586DBF1` |
| `design/MATRIX_DAILY_SPEC.md` | `83FBEA63B49624E32D3F7E219FD1551C1B4B318B654B2761ABA141ACF35C8358` |
| 375截图 | `309B7AE8FA67EB7F9DFFB842474A51992233A64BE761734F5806560038185950` |
| 390截图 | `3FDA0ABFC4C026E81D227D86AF4A542131EC7AC514DDA7091EACC99227DF9A92` |
| 428截图 | `E66CDAE486D46E1FDDCA4BDE04E67DC5DB97EC64341E98CBDE7B83E8861D70C7` |
| partial 390截图 | `50C4DEAFF4DF33E35B1624679DFFC730B1EE19AD5C07F9338026A53B7C47D483` |
| weak 390截图 | `17BD739DE5D490AE084C2CF82FBBA07EFE9B074FE0001055938E2CA305F82485` |

独立静态入口：`qa/test_ui_gate4_static.py`，SHA256=`CF15AD5CD7F6E806B17685B3554C2BF4795821D162BAF418A63478928BF768D1`。

## 静态判断

- 原稿：明确标识`generation_type=original`与只读根版本；所有事实值缺失时保持`—/待接口返回`。
- 父子链：当前子版本明确展示`parent_package_id`，并写明“不回写父版本”。
- 不可覆盖：操作区只有“查看只读原稿/新建子版本”，不存在保存或覆盖原稿动作。
- `partial`：保留已返回结构，只允许返回任务进度，不展示创建子版本。
- `forbidden`：隐藏任务、账号、版本和引用结构，仅返回内容页。
- `weak`：保留快照，两个版本动作均设置原生`disabled`且点击处理再次拒绝执行。
- 三宽：文件实际宽度分别为375/390/428；三档设计截图可视检查无横向截断。状态控件及通用按钮CSS最小高度44px，验收记录的三档实测为10个可见热区全部≥44px。
- 接口真实性：原型反复标注“结构示意/待接口返回”；当前frontend路由不存在`/content/matrix-daily/package/:packageId/versions`，也没有矩阵版本页组件。因此不得把本门写成真实接口页面已完成。

独立静态测试：`4 passed`；Ruff与格式检查通过。五张扩展名为`.png`的证据文件实际为JPEG编码，但尺寸、可读性与对应状态内容有效；这是交付命名一致性提示，不影响本门核心事实表达，后续正式交付建议统一扩展名与编码。

Ponytail复杂度审查：原型状态配置集中、无额外业务抽象；`Lean already. Ship.`
