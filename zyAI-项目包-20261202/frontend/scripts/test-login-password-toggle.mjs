import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(new URL("../src/views/auth/LoginView.vue", import.meta.url), "utf8");

test("password visibility uses one native, named 44px toggle button", () => {
  assert.match(source, /<template\s+#right-icon>/);
  assert.match(source, /<button[\s\S]*?class="auth-password-toggle"[\s\S]*?type="button"/);
  assert.match(source, /:aria-label="showPassword \? '隐藏密码' : '显示密码'"/);
  assert.match(source, /@click="showPassword = !showPassword"/);
  assert.match(source, /<van-icon\s+:name="showPassword \? 'eye-o' : 'closed-eye'"\s*\/>/);
  assert.doesNotMatch(source, /:right-icon="showPassword/);
  assert.doesNotMatch(source, /@click-right-icon=/);

  const rule = source.match(/\.auth-password-toggle\s*\{([\s\S]*?)\}/)?.[1] ?? "";
  assert.match(rule, /(?:min-)?width:\s*44px/);
  assert.match(rule, /(?:min-)?height:\s*44px/);
});
