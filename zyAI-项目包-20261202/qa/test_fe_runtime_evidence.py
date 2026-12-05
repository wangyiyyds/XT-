"""Reproducible file/measurement checks for the FE R4 runtime evidence."""

import hashlib
import json
from pathlib import Path


PROJECT = Path(__file__).parents[1]
EVIDENCE = PROJECT / "frontend/evidence/TKT-AI-101-FE"
EXPECTED = {
    "create-375.png": "FAEA1C95FB55024BA063CCC2E9CE19E68FB58CE76E71FD95ED04F42EE04158FA",
    "create-390.png": "B2ADAE2219D7BD99655A8A3192D008A0C306B4647C9DD714978D97E8C7A1CB6A",
    "create-428.png": "9E73E00AC24C8AB25E9AEA93726A8350CD660609B090CBBFFBBBEC23AD8BF1BA",
    "task-partial-375.png": "9D1D6A56EA5A0396547708EE1BB80070C07B6529C801B5C17479F331CB8A36B8",
    "task-partial-390.png": "DC713D16A5DC492E37C3D5C3C1A3B153D4B3884DFEA9E8BD32121359D68D7233",
    "task-partial-428.png": "FCC79F6C925E56DF355C937D10648E1B0B09ACDFACDFC11FBFDA0D12842332E7",
}

SOURCE_HASHES = {
    "frontend/src/views/content/MatrixDailyCreateView.vue": (
        "C309557391E2366BCA9FD83291199470C1D3A1C31328AF90947B251707F3BDFC"
    ),
    "frontend/src/views/content/MatrixDailyTaskView.vue": (
        "D7C0FA01F4FE3D8376C27EA6D27674B0AE14A85486EE7F5AE19539C0F1427BEC"
    ),
}

for name, expected_hash in EXPECTED.items():
    actual = hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest().upper()
    assert actual == expected_hash

for name, expected_hash in SOURCE_HASHES.items():
    actual = hashlib.sha256((PROJECT / name).read_bytes()).hexdigest().upper()
    assert actual == expected_hash

measurements = json.loads((EVIDENCE / "runtime-measurements.json").read_text(encoding="utf-8"))
assert [row["viewport_width"] for row in measurements["create_page"]] == [375, 390, 428]
assert [row["viewport_width"] for row in measurements["partial_task_page"]] == [375, 390, 428]
for row in measurements["create_page"] + measurements["partial_task_page"]:
    assert row["scroll_width"] == row["client_width"]
    assert row["main_scroll_width"] == row["main_client_width"]
    assert row["fixed_bottom_bars"] == 0
    assert row["visible_text_complete"] is True
    assert row["body_obscured"] is False
for row in measurements["create_page"]:
    assert row["cell_overflows"] == 0
    assert row["cell_title_overflows"] == 0
    assert min(row["selection_icon_widths"]) >= 20
    assert min(row["action_heights"]) >= 44
for row in measurements["partial_task_page"]:
    assert row["overflowing_descendants"] == 0
    assert row["text_block_overflows"] == 0
    assert min(row["recovery_action_heights"]) >= 44

create_source = (PROJECT / "frontend/src/views/content/MatrixDailyCreateView.vue").read_text(
    encoding="utf-8"
)
task_source = (PROJECT / "frontend/src/views/content/MatrixDailyTaskView.vue").read_text(
    encoding="utf-8"
)
assert "overflow-x: clip" not in create_source
assert "overflow-x: clip" not in task_source
assert ".van-cell__title" in create_source and "min-width: 0" in create_source
assert ".task-page > *" in task_source and "min-width: 0" in task_source

api = (PROJECT / "frontend/src/api/contentMarketing.ts").read_text(encoding="utf-8")
assert "/packages" not in api
assert hashlib.sha256((PROJECT / "frontend/pnpm-lock.yaml").read_bytes()).hexdigest().upper() == (
    "1D30498EC1DDB7B060B18969125272262C5245202927903B1DE71AF06798E89C"
)
assert hashlib.sha256((PROJECT / "backend/uv.lock").read_bytes()).hexdigest().upper() == (
    "7FE3F3B8D5192B213E79050E796C7FF59D05DD1300AE1CDFAF45B9A28129DDAA"
)

print("FE R4 runtime evidence: 6 screenshots, 6 measurements, sources and locks verified")
