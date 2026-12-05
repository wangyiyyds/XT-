# TKT-AI-104-UI-R1 密码显隐控件复验

- 决定：`APPROVE`
- 复验范围：仅旧缺陷 `UI104-REV-01`
- 页面：`/auth/login`
- FE-R1源码 SHA256：`D4A136FDE53E078210B2D39F68A9E6358CC4FDE5506B18F3F7C6E569D464E728`
- 专项测试 SHA256：`1159A0DF55EC2B1BC173DD6638FC33C8933FCD0CC796B2BA7C058E5CC0D35222`
- FE manifest SHA256：`BE3C9D52C223F8516CB000A271867381031FDE98332F59539A32DA51320FFA1F`

## 复验步骤与健康度

1. **打开R1登录候选：通过。** 当前DOM只出现一个名为“显示密码”的原生按钮，`type=button`、`tabIndex=0`。
2. **三宽热区与回流：通过。** 375/390/428下按钮均为44×44px，`document.scrollWidth == clientWidth`，越界元素为0。
3. **动态名称与状态：通过。** 初始为“显示密码”/`password`；激活后为“隐藏密码”/`text`；再次激活恢复“显示密码”/`password`，焦点仍停留在按钮。
4. **键盘契约：通过。** 运行DOM为原生 `<button type="button">`、位于自然Tab顺序且无键盘事件拦截；配套专项测试确认未退化回非语义right-icon事件。按HTML原生控件契约，Enter与Space均触发该按钮的click状态转换。

## 三宽新证据

| 宽度 | 热区 | 语义/焦点 | 动态名称与密码类型 | 截图 SHA256 |
|---|---|---|---|---|
| 375 | 44×44 | 原生BUTTON / type=button / tabIndex=0 | 显示密码→隐藏密码→显示密码；password→text→password | `2BBE17836B2E274BB8BA23EFC767CDC45BD4F313A7D2A9383CD2DEFA9A3F748B` |
| 390 | 44×44 | 原生BUTTON / type=button / tabIndex=0 | 显示密码→隐藏密码→显示密码；password→text→password | `A22BCCBD2BAEDEC7F325BEB06966DD2C8597D10685D49BB970558DD93FA834A1` |
| 428 | 44×44 | 原生BUTTON / type=button / tabIndex=0 | 显示密码→隐藏密码→显示密码；password→text→password | `E6D26980513FF80087DD4FC7A84A25DD0AC6EFA85F4684CD63826941714C2495` |

完整测量：`r1/evidence/r1-password-toggle-measurements.json`。

## 测试与证据边界

- `node --test frontend/scripts/test-login-password-toggle.mjs`：1 passed、0 failed。
- FE manifest内3个artifact、2个source逐项真实哈希匹配，0违规。
- Impeccable对本次冻结登录组件扫描0项。
- In-app Browser键盘注入器对校准用原生链接同样不产生默认激活，因此没有把该工具限制误判为候选缺陷；键盘结论绑定实际原生按钮DOM、自然焦点属性、无拦截源码和专项反向测试。
- 本轮未提交登录表单，未连接后端、数据库、真实账号、模型、计费、平台，也未部署、上传或发布。

结论：旧缺陷 `UI104-REV-01` 已在本票范围内关闭；不外推其他UI页面或完整用户测试链路。
