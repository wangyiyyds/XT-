const STORAGE_PREFIX = "zhiying_idempotency_intents:v1";
const STORAGE_ERROR_MESSAGE = "无法安全读取任务提交记录，请修复浏览器会话存储后重试。";

export class IdempotencyStorageError extends Error {
  constructor() {
    super(STORAGE_ERROR_MESSAGE);
    this.name = "IdempotencyStorageError";
  }
}

export interface StoredIntent {
  fingerprint: string;
  key: string;
}

type StoredIntents = Record<string, StoredIntent>;
type IntentStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function storageKey(accountId: number) {
  return `${STORAGE_PREFIX}:${accountId}`;
}

function isIntent(value: unknown): value is StoredIntent {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const intent = value as Record<string, unknown>;
  return (
    typeof intent.fingerprint === "string" && intent.fingerprint.length > 0 &&
    typeof intent.key === "string" && intent.key.length > 0 &&
    Object.keys(intent).every((key) => key === "fingerprint" || key === "key")
  );
}

function parseIntents(raw: string | null): StoredIntents {
  if (raw === null) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error();
    const entries = Object.entries(parsed);
    if (!entries.every(([action, intent]) => action.length > 0 && isIntent(intent))) throw new Error();
    return Object.fromEntries(entries);
  } catch {
    throw new IdempotencyStorageError();
  }
}

export function createIdempotencyIntentStore(
  storage: IntentStorage,
  createUuid: () => string = () => crypto.randomUUID(),
) {
  function read(accountId: number) {
    try {
      const key = storageKey(accountId);
      const raw = storage.getItem(key);
      return { key, raw, intents: parseIntents(raw) };
    } catch (error) {
      if (error instanceof IdempotencyStorageError) throw error;
      throw new IdempotencyStorageError();
    }
  }

  function get(accountId: number, action: string, fingerprint: string): StoredIntent {
    const { key, intents } = read(accountId);
    const current = intents[action];
    if (current?.fingerprint === fingerprint) return current;

    const intent = { fingerprint, key: `${action}-${createUuid()}` };
    try {
      storage.setItem(key, JSON.stringify({ ...intents, [action]: intent }));
    } catch {
      throw new IdempotencyStorageError();
    }
    return intent;
  }

  function clear(accountId: number, action: string, intent: StoredIntent): boolean {
    try {
      const { key, intents } = read(accountId);
      const current = intents[action];
      if (current?.fingerprint !== intent.fingerprint || current.key !== intent.key) return false;
      delete intents[action];
      if (Object.keys(intents).length) storage.setItem(key, JSON.stringify(intents));
      else storage.removeItem(key);
      return true;
    } catch {
      return false;
    }
  }

  return { get, clear };
}

const browserStore = createIdempotencyIntentStore(sessionStorage);
export const getIdempotencyIntent = browserStore.get;
export const clearIdempotencyIntent = browserStore.clear;
