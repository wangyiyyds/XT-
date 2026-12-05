import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(new URL("../src/views/auth/LoginView.vue", import.meta.url), "utf8");

test("login opens the workspace by default without forcing persona onboarding", () => {
  assert.match(
    source,
    /const redirect = typeof route\.query\.redirect === "string" \? route\.query\.redirect : "\/workspace";/,
  );
  assert.match(source, /await router\.replace\(redirect\);/);
  assert.doesNotMatch(source, /if \(!auth\.user\?\.role_ready\)/);
  assert.doesNotMatch(source, /router\.replace\(\{ name: "role-settings"/);
});
