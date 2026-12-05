import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../frontend/package.json", import.meta.url));
const ts = require("typescript");

const source = fs.readFileSync(
  new URL("../frontend/src/utils/idempotencyIntent.ts", import.meta.url),
  "utf8",
);
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
}).outputText;
globalThis.sessionStorage = {
  getItem: () => null,
  setItem: () => {},
  removeItem: () => {},
};
const api = await import(`data:text/javascript,${encodeURIComponent(js)}`);

const malformedStorage = {
  getItem: () => "{corrupted-json",
  setItem: () => {},
  removeItem: () => {},
};

assert.throws(
  () => api.createIdempotencyIntentStore(malformedStorage).get(7, "create", "same-request"),
  "损坏的未知意图必须fail-closed，不能生成新键继续请求",
);

const unreadableStorage = {
  getItem: () => {
    throw new Error("storage read denied");
  },
  setItem: () => {},
  removeItem: () => {},
};

assert.throws(
  () => api.createIdempotencyIntentStore(unreadableStorage).get(7, "retry", "same-task"),
  "读取异常必须fail-closed，即使写接口偶然仍可用也不能生成新键",
);
