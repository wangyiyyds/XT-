import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "typescript";

const source = fs.readFileSync(new URL("../src/utils/idempotencyIntent.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
const bootstrap = new Map();
globalThis.sessionStorage = {
  getItem: (key) => bootstrap.get(key) ?? null,
  setItem: (key, value) => bootstrap.set(key, value),
  removeItem: (key) => bootstrap.delete(key),
};
const api = await import(`data:text/javascript,${encodeURIComponent(js)}`);

function harness(initial, failure = "") {
  const values = new Map(initial ? [["zhiying_idempotency_intents:v1:1", initial]] : []);
  const writes = [];
  let uuids = 0;
  let network = 0;
  let setCalls = 0;
  const storage = {
    getItem(key) {
      if (failure === "get") throw new Error("blocked");
      return values.get(key) ?? null;
    },
    setItem(key, value) {
      setCalls += 1;
      if (failure === "set" || (failure === "second-set" && setCalls === 2)) throw new Error("blocked");
      writes.push([key, value]);
      values.set(key, value);
    },
    removeItem(key) { values.delete(key); },
  };
  const store = api.createIdempotencyIntentStore(storage, () => `uuid-${++uuids}`);
  function submit(action = "create", fingerprint = "same") {
    const intent = store.get(1, action, fingerprint);
    network += 1;
    return intent;
  }
  return { store, submit, values, writes, counts: () => ({ uuids, network, setCalls }) };
}

for (const [label, initial, failure, expectedUuids] of [
  ["malformed JSON", "{", "", 0],
  ["getItem throws", null, "get", 0],
  ["invalid root", "[]", "", 0],
  ["invalid current entry", JSON.stringify({ create: { fingerprint: "same" } }), "", 0],
  ["setItem throws", null, "set", 1],
]) {
  const h = harness(initial, failure);
  assert.throws(() => h.submit(), (error) => error?.name === "IdempotencyStorageError", label);
  assert.equal(h.counts().uuids, expectedUuids, `${label}: UUID只能是完整写入前的内存候选`);
  assert.equal(h.counts().network, 0, `${label}: 不得发网络`);
  assert.equal(h.writes.length, 0, `${label}: 不得覆盖存储`);
}

const fresh = harness(null);
const first = fresh.submit();
assert.equal(fresh.counts().network, 1, "真实null key可正常提交");
assert.equal(fresh.counts().setCalls, 1, "null key只允许一次完整JSON原子写入");
assert.match(fresh.values.get("zhiying_idempotency_intents:v1:1"), /fingerprint/, "首次意图必须先持久化");
assert.equal(fresh.submit().key, first.key, "未知结果刷新后应复用键");
const changed = fresh.submit("create", "changed");
assert.notEqual(changed.key, first.key, "语义变化应生成新键");
assert.equal(fresh.store.clear(1, "create", first), false, "旧成功不得清新意图");
assert.equal(fresh.store.clear(1, "create", changed), true, "成功只清精确当前意图");

const secondWriteTrap = harness(null, "second-set");
secondWriteTrap.submit();
assert.equal(secondWriteTrap.counts().setCalls, 1, "不得依赖第二次setItem完成意图持久化");
assert.match(secondWriteTrap.values.get("zhiying_idempotency_intents:v1:1"), /fingerprint/, "不得遗留空探针");

const oldRaw = JSON.stringify({ queue: { fingerprint: "old", key: "queue-old" } });
const failedWrite = harness(oldRaw, "set");
assert.throws(() => failedWrite.submit(), (error) => error?.name === "IdempotencyStorageError");
assert.equal(failedWrite.counts().network, 0, "完整写失败不得发网络");
assert.equal(failedWrite.values.get("zhiying_idempotency_intents:v1:1"), oldRaw, "完整写失败必须保留旧值");
assert.notEqual(failedWrite.values.get("zhiying_idempotency_intents:v1:1"), "{}", "不得遗留空探针");

const accounts = new Map();
const scopedStorage = {
  getItem: (key) => accounts.get(key) ?? null,
  setItem: (key, value) => accounts.set(key, value),
  removeItem: (key) => accounts.delete(key),
};
const scoped = api.createIdempotencyIntentStore(scopedStorage);
const a1 = scoped.get(1, "create", "same");
const b1 = scoped.get(2, "create", "same");
assert.notEqual(a1.key, b1.key, "A/B账号键必须隔离");
scoped.clear(1, "create", a1);
assert.equal(scoped.get(2, "create", "same").key, b1.key, "A迟到成功/失败不得改B");

const views = [
  "src/views/content/MatrixDailyCreateView.vue",
  "src/views/content/MatrixDailyTaskView.vue",
].map((file) => fs.readFileSync(new URL(`../${file}`, import.meta.url), "utf8")).join("\n");
assert.doesNotMatch(views, /真实引用\s*\{\{[^}]*actual_citation_count|实际引用：\s*\{\{/, "占位0不得显示为真实引用数量");
assert.match(views, /尚未产生|未返回引用明细/, "必须诚实表达引用事实尚未到位");
console.log("idempotency/citation checks: 32 passed");
