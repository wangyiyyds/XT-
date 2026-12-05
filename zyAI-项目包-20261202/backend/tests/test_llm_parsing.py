import pytest

from app.services.llm import (
    CHAT_COPY_INSTRUCTIONS,
    _build_chat_messages,
    _extract_history_duration,
    _load_json_content,
    _parse_script_plan,
)


def test_chat_messages_request_complete_markdown_copy_instead_of_json() -> None:
    messages = _build_chat_messages(
        "基础系统提示",
        "Java入门",
        "加强开头钩子",
        [{"role": "assistant", "content": "上一版文案"}],
    )

    assert messages[0] == {"role": "system", "content": "基础系统提示"}
    assert messages[1] == {"role": "system", "content": CHAT_COPY_INSTRUCTIONS}
    assert "完整的 Markdown 视频口播文案" in messages[1]["content"]
    assert "不要输出 JSON" in messages[1]["content"]
    assert "视频标题" in messages[1]["content"]
    assert "完整口播正文" in messages[1]["content"]
    assert "不要输出总时长" in messages[1]["content"]
    assert "其他拍摄提示" in messages[1]["content"]
    assert messages[2] == {"role": "assistant", "content": "上一版文案"}
    assert "选题：Java入门" in messages[-1]["content"]
    assert "要求：加强开头钩子" in messages[-1]["content"]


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


def test_parse_script_plan_rebalances_scenes_to_requested_duration() -> None:
    content = """
    {
      "title": "时长修复测试",
      "total_duration": 65,
      "target_platform": "抖音",
      "scenes": [
        {
          "index": 1,
          "duration": 25,
          "narration": "开场内容",
          "visual_description": "开场画面",
          "text_overlay": "开场"
        },
        {
          "index": 2,
          "duration": 25,
          "narration": "主体内容",
          "visual_description": "主体画面",
          "text_overlay": "主体"
        },
        {
          "index": 3,
          "duration": 25,
          "narration": "结尾内容",
          "visual_description": "结尾画面",
          "text_overlay": "结尾"
        }
      ],
      "bgm_suggestion": "轻快音乐",
      "hashtags": []
    }
    """

    plan = _parse_script_plan(content, requested_duration=60)

    assert plan.total_duration == 60
    assert sum(scene.duration for scene in plan.scenes) == 60
    assert [scene.duration for scene in plan.scenes] == [20, 20, 20]


def test_parse_script_plan_uses_declared_duration_without_explicit_request() -> None:
    content = """
    {
      "title": "声明时长测试",
      "total_duration": 45,
      "target_platform": "视频号",
      "scenes": [
        {
          "index": 1,
          "duration": 30,
          "narration": "第一段",
          "visual_description": "第一段画面",
          "text_overlay": "第一段"
        },
        {
          "index": 2,
          "duration": 30,
          "narration": "第二段",
          "visual_description": "第二段画面",
          "text_overlay": "第二段"
        }
      ],
      "bgm_suggestion": "舒缓音乐",
      "hashtags": []
    }
    """

    plan = _parse_script_plan(content)

    assert plan.total_duration == 45
    assert sum(scene.duration for scene in plan.scenes) == 45


def test_extract_history_duration_preserves_latest_structured_copy_length() -> None:
    history = [
        {"role": "assistant", "content": "普通聊天内容"},
        {
            "role": "assistant",
            "content": '{"title":"上一版","total_duration":60,"scenes":[]}',
        },
    ]

    assert _extract_history_duration(history) == 60
