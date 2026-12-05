import pytest

from app.services.llm import _load_json_content, _parse_script_plan


@pytest.mark.parametrize(
    ("input_name", "expected"),
    [
        ("抖音", "douyin"),
        ("快手", "kuaishou"),
        ("视频号", "wechat"),
        ("微信视频号", "wechat"),
    ],
)
def test_parse_script_plan_normalizes_platform_aliases(input_name: str, expected: str) -> None:
    content = f"""
```json
{{
  "title": "平台别名测试",
  "total_duration": 15,
  "target_platform": "{input_name}",
  "scenes": [
    {{
      "index": 1,
      "duration": 15,
      "narration": "这是一段用于验证视频方案解析的旁白。",
      "visual_description": "竖屏办公场景，主体清晰。",
      "text_overlay": "方案测试"
    }}
  ],
  "bgm_suggestion": "轻快纯音乐",
  "hashtags": ["#测试"]
}}
```
"""

    plan = _parse_script_plan(content)

    assert plan.target_platform == expected


def test_load_json_content_accepts_short_model_preamble() -> None:
    parsed = _load_json_content('方案如下：\n{"items":[{"title":"示例","angle":"解释"}]}')

    assert parsed["items"][0]["title"] == "示例"
