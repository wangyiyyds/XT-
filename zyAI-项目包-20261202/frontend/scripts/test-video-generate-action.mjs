import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(
  new URL("../src/views/content/TopicChatView.vue", import.meta.url),
  "utf8",
);
const routerSource = fs.readFileSync(
  new URL("../src/router/index.ts", import.meta.url),
  "utf8",
);

test("content-only chat does not present video generation as the primary action", () => {
  assert.doesNotMatch(source, /class="video-generate-action"/);
  assert.doesNotMatch(source, /@click="startVideo"/);
  assert.doesNotMatch(source, /class="copy-generate-action"/);
  assert.doesNotMatch(source, /@click="generateCopy"/);
});

test("the main content routes remain topic, copy chat, and copy editing", () => {
  assert.match(routerSource, /path: "\/content\/topics\/:id\/chat"/);
  assert.match(routerSource, /path: "\/content\/scripts\/:id\/edit"/);
  assert.doesNotMatch(routerSource, /path: "\/content\/scripts\/:id\/video"/);
});
