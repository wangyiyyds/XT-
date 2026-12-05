import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../frontend/package.json", import.meta.url));
const ts = require("typescript");
const source = fs.readFileSync(new URL("../frontend/src/utils/idempotencyIntent.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
globalThis.sessionStorage = {
  getItem: () => null,
  setItem: () => {},
  removeItem: () => {},
};
const api = await import(`data:text/javascript,${encodeURIComponent(js)}`);

const values = new Map();
let network = 0;
let setCalls = 0;
const storage = {
  getItem: (key) => values.get(key) ?? null,
  setItem(key, value) {
    setCalls += 1;
    if (value !== "{}") throw new Error("quota exceeded");
    values.set(key, value);
  },
  removeItem: (key) => values.delete(key),
};
const store = api.createIdempotencyIntentStore(storage, () => "new-uuid");
const submit = () => {
  const intent = store.get(1, "create", "same-request");
  network += 1;
  return intent;
};

assert.throws(() => submit(), (error) => error?.name === "IdempotencyStorageError");
assert.equal(network, 0, "较大JSON持久化失败时不得发网络");
assert.equal(setCalls, 1, "首次持久化只能单次写入完整意图JSON");
assert.equal(values.has("zhiying_idempotency_intents:v1:1"), false, "完整写失败不得遗留空probe标记");

console.log("storage atomicity regression passed");
