"""Dependency-free frozen-source check for the FE atomic storage revision."""

from hashlib import sha256
from pathlib import Path


SOURCE = Path(__file__).parents[1] / "frontend/src/utils/idempotencyIntent.ts"
raw = SOURCE.read_bytes()
text = raw.decode("utf-8")

assert sha256(raw).hexdigest().upper() == "8F294088FAF195B036BFED666644644BA00E0361170B140C4983F7FE1A81F2C9"
get_start = text.index("  function get(")
clear_start = text.index("  function clear(")
get_body = text[get_start:clear_start]
assert get_body.count("storage.setItem(") == 1
assert 'storage.setItem(key, "{}")' not in get_body
assert "JSON.stringify({ ...intents, [action]: intent })" in get_body
assert get_body.index("storage.setItem(") < get_body.index("return intent;")
assert "throw new IdempotencyStorageError();" in get_body

print("FE idempotency R3 frozen static gate: 7 checks passed")
