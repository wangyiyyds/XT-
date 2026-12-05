"""Static independent gate for the implemented Gate 4 design prototype."""

import re
import struct
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
PROTOTYPE = PROJECT / "design" / "prototype" / "index.html"


def _image_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as image:
        signature = image.read(8)
        if signature == b"\x89PNG\r\n\x1a\n":
            length = struct.unpack(">I", image.read(4))[0]
            assert image.read(4) == b"IHDR"
            width, height = struct.unpack(">II", image.read(8))
            assert length == 13
            return width, height
        image.seek(0)
        assert image.read(2) == b"\xff\xd8"
        while True:
            assert image.read(1) == b"\xff"
            marker = image.read(1)[0]
            while marker == 0xFF:
                marker = image.read(1)[0]
            length = struct.unpack(">H", image.read(2))[0]
            if marker in {0xC0, 0xC1, 0xC2}:
                image.read(1)
                height, width = struct.unpack(">HH", image.read(4))
                return width, height
            image.seek(length - 2, 1)


def test_original_parent_child_and_no_overwrite_actions_are_explicit():
    html = PROTOTYPE.read_text(encoding="utf-8")
    version_screen = html[html.index('data-screen="matrixversions"') :]
    version_screen = version_screen[: version_screen.index("</section>")]
    button_labels = re.findall(r"<button[^>]*>(.*?)</button>", version_screen, re.DOTALL)
    plain_labels = [re.sub(r"<[^>]+>", "", label).strip() for label in button_labels]

    assert "original · 版本ID —" in version_screen
    assert "当前子版本 · parent_package_id —" in version_screen
    assert "不回写父版本" in version_screen
    assert "新建子版本" in plain_labels
    assert not any(label in {"保存原稿", "覆盖原稿", "保存当前版本"} for label in plain_labels)


def test_partial_forbidden_and_weak_action_gates_are_implemented():
    html = PROTOTYPE.read_text(encoding="utf-8")

    assert 'partial: { icon: "#i-info"' in html
    assert 'actionOne: "返回任务进度", actionTwo: ""' in html
    assert 'forbidden: { icon: "#i-lock"' in html
    assert "showContent: false" in html
    assert 'weak: { icon: "#i-clock"' in html
    assert "disabled: true" in html
    assert "actionOne.disabled = Boolean(config.disabled)" in html
    assert "actionTwo.disabled = Boolean(config.disabled)" in html


def test_gate4_screenshots_have_the_claimed_real_viewport_widths():
    visuals = PROJECT / "design" / "visuals"
    expected = {
        "mobile-matrix-version-diff-375.png": 375,
        "mobile-matrix-version-diff-390.png": 390,
        "mobile-matrix-version-diff-428.png": 428,
        "mobile-matrix-version-diff-partial-390.png": 390,
        "mobile-matrix-version-diff-weak-390.png": 390,
    }

    assert {name: _image_size(visuals / name)[0] for name in expected} == expected


def test_prototype_does_not_masquerade_as_a_connected_frontend_feature():
    html = PROTOTYPE.read_text(encoding="utf-8")
    router = (PROJECT / "frontend" / "src" / "router" / "index.ts").read_text(encoding="utf-8")
    frontend_files = {path.name for path in (PROJECT / "frontend" / "src").rglob("*.vue")}

    assert "结构示意 · 内容待接口返回" in html
    assert "账号名称待接口返回" in html
    assert "/content/matrix-daily/package/" not in router
    assert not any("Version" in name and "Matrix" in name for name in frontend_files)
