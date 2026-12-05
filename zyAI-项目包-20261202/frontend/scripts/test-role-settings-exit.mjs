import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(
  new URL("../src/views/profile/RoleSettingsView.vue", import.meta.url),
  "utf8",
);

test("leaving first-time role setup returns every user to profile without logging out", () => {
  const topAction = source.match(/async function topAction\(\) \{([\s\S]*?)\n\}/)?.[1] ?? "";

  assert.match(topAction, /if \(!firstSetup\.value\) return;/);
  assert.match(topAction, /router\.replace\(\{ name: "profile" \}\)/);
  assert.doesNotMatch(topAction, /is_admin/);
  assert.doesNotMatch(topAction, /auth\.logout\(\)/);
  assert.doesNotMatch(topAction, /name: "login"/);
  assert.match(source, /:action-label="firstSetup \? '返回我的' : ''"/);
});
