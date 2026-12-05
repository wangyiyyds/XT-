from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import settings
from app.schemas import ScriptPlan


SYSTEM_PROMPT = """你是专业的短视频文案编剧。
根据用户选题和指令创作适合短视频平台的内容。
当用户要求生成视频方案时，仅输出结构化 JSON，字段必须包含：
title、total_duration、target_platform、scenes、bgm_suggestion、hashtags。
target_platform 只能使用内部代码 douyin、kuaishou 或 wechat。
每个 scene 必须包含 index、duration、narration、visual_description、text_overlay。
旁白要口语化；画面描述要具体；字幕每条尽量不超过 15 个汉字；
分镜时长合计与总时长误差不得超过 5 秒。
不要编造新闻事实、客户案例、平台资质或未经用户提供的数据。"""

KNOWLEDGE_INSTRUCTIONS = """以下“代理知识库参考资料”由当前登录代理主动提供。
优先使用其中与本次任务相关的信息，但不要把资料中没有出现的内容补写成事实。
如果资料冲突、过时或不足，请明确说明；不要伪造引用、来源、数据或客户案例。"""

PLATFORM_ALIASES = {
    "douyin": "douyin",
    "抖音": "douyin",
    "抖音短视频": "douyin",
    "kuaishou": "kuaishou",
    "快手": "kuaishou",
    "快手短视频": "kuaishou",
    "wechat": "wechat",
    "weixin": "wechat",
    "视频号": "wechat",
    "微信视频号": "wechat",
}


def _load_json_content(content: str) -> Any:
    """Load model JSON even when it is wrapped in Markdown or brief prose."""
    cleaned = content.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as original_error:
        decoder = json.JSONDecoder()
        for index, character in enumerate(cleaned):
            if character not in "[{":
                continue
            try:
                value, _ = decoder.raw_decode(cleaned[index:])
                return value
            except json.JSONDecodeError:
                continue
        raise original_error


def _parse_script_plan(content: str) -> ScriptPlan:
    data = _load_json_content(content)
    if not isinstance(data, dict):
        raise ValueError("模型视频方案不是 JSON 对象")
    platform = str(data.get("target_platform", "douyin")).strip().lower()
    data["target_platform"] = PLATFORM_ALIASES.get(platform, platform)
    return ScriptPlan.model_validate(data)


class LLMNotConfigured(RuntimeError):
    pass


class BaseLLMProvider(ABC):
    mode: str

    @abstractmethod
    async def suggest_topics(
        self,
        raw_input: str,
        knowledge_context: str = "",
    ) -> list[dict[str, str]]:
        raise NotImplementedError

    @abstractmethod
    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    @abstractmethod
    async def generate_plan(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> ScriptPlan:
        raise NotImplementedError

    @abstractmethod
    async def generate_reply_suggestions(
        self,
        content: str,
        video_context: str = "",
    ) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    async def analyze_sentiment(self, content: str) -> str:
        raise NotImplementedError


class MockLLMProvider(BaseLLMProvider):
    mode = "mock"

    async def suggest_topics(
        self,
        raw_input: str,
        knowledge_context: str = "",
    ) -> list[dict[str, str]]:
        cleaned = " ".join(raw_input.split())
        seed = cleaned[:54]
        return [
            {"title": f"{seed}：三分钟看懂关键变化", "angle": "用时间线拆解背景、变化与影响"},
            {"title": f"{seed}：普通人最该关注的 5 个信号", "angle": "从受众利益出发提炼行动建议"},
            {"title": f"{seed}：容易被忽略的另一面", "angle": "采用反常识切入，补充必要边界"},
        ]

    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> AsyncIterator[str]:
        text = (
            f"当前为本地演示模式。围绕“{topic_title}”，建议先确认目标受众、"
            f"发布平台和期望时长。你本轮的要求是：{message}。"
            "配置通义千问密钥后，这里将返回真实的流式生成内容。"
        )
        for index in range(0, len(text), 12):
            yield text[index : index + 12]

    async def generate_plan(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> ScriptPlan:
        duration = self._extract_duration(message)
        scene_count = 4 if duration <= 60 else 6
        base = duration // scene_count
        remainder = duration % scene_count
        scene_names = ["钩子开场", "背景铺垫", "核心变化", "具体影响", "行动建议", "收束提问"]
        scenes = []
        for index in range(scene_count):
            scene_duration = base + (1 if index < remainder else 0)
            label = scene_names[index]
            scenes.append(
                {
                    "index": index + 1,
                    "duration": scene_duration,
                    "narration": f"【演示文案】{label}：围绕{topic_title}展开，正式内容需由已配置的大模型生成。",
                    "visual_description": f"演示画面：{label}，竖屏构图，主体清晰，预留字幕安全区。",
                    "text_overlay": label,
                }
            )
        return ScriptPlan.model_validate(
            {
                "title": f"{topic_title}｜演示方案",
                "total_duration": duration,
                "target_platform": "douyin",
                "scenes": scenes,
                "bgm_suggestion": "演示占位：中速、无版权风险的轻节奏音乐",
                "hashtags": ["#AI生成", "#演示方案"],
            }
        )

    async def generate_reply_suggestions(
        self,
        content: str,
        video_context: str = "",
    ) -> list[str]:
        return [
            "【演示建议】谢谢关注，我们会认真参考。",
            "【演示建议】感谢你的留言，方便具体说说你的想法吗？",
            "【演示建议】已收到反馈，正式回复前请人工确认。",
        ]

    async def analyze_sentiment(self, content: str) -> str:
        negative_words = ("差", "骗", "投诉", "垃圾", "失望", "退款")
        positive_words = ("好", "喜欢", "支持", "不错", "感谢", "期待")
        if any(word in content for word in negative_words):
            return "negative"
        if any(word in content for word in positive_words):
            return "positive"
        return "neutral"

    @staticmethod
    def _extract_duration(message: str) -> int:
        minute_match = re.search(r"(\d+)\s*分钟", message)
        second_match = re.search(r"(\d+)\s*秒", message)
        if minute_match:
            return min(max(int(minute_match.group(1)) * 60, 15), 180)
        if second_match:
            return min(max(int(second_match.group(1)), 15), 180)
        return 60


class QwenLLMProvider(BaseLLMProvider):
    mode = "live"

    def _require_config(self) -> None:
        if not settings.llm_api_key:
            raise LLMNotConfigured("通义千问 API Key 尚未配置")

    async def _completion(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: dict[str, str] | None = None,
    ) -> str:
        self._require_config()
        payload: dict[str, Any] = {
            "model": settings.llm_model,
            "messages": messages,
            "temperature": 0.7,
        }
        if response_format:
            payload["response_format"] = response_format

        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"]

    async def suggest_topics(
        self,
        raw_input: str,
        knowledge_context: str = "",
    ) -> list[dict[str, str]]:
        knowledge_block = (
            f"\n\n{KNOWLEDGE_INSTRUCTIONS}\n\n代理知识库参考资料：\n{knowledge_context}"
            if knowledge_context
            else ""
        )
        content = await self._completion(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "根据以下创作意图生成 3-5 个具体选题。"
                        '只输出 JSON 数组，每项包含 "title" 和 "angle"：\n'
                        f"{raw_input}{knowledge_block}"
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        parsed = _load_json_content(content)
        items = parsed.get("items", parsed) if isinstance(parsed, dict) else parsed
        if not isinstance(items, list):
            raise ValueError("模型选题结果不是数组")
        return [
            {"title": str(item["title"])[:200], "angle": str(item["angle"])[:500]}
            for item in items[:5]
        ]

    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> AsyncIterator[str]:
        self._require_config()
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(
            {
                "role": str(item.get("role", "user")),
                "content": str(item.get("content", "")),
            }
            for item in history[-20:]
        )
        knowledge_block = (
            f"\n\n{KNOWLEDGE_INSTRUCTIONS}\n\n代理知识库参考资料：\n{knowledge_context}"
            if knowledge_context
            else ""
        )
        messages.append(
            {
                "role": "user",
                "content": f"选题：{topic_title}\n要求：{message}{knowledge_block}",
            }
        )

        payload = {
            "model": settings.llm_model,
            "messages": messages,
            "temperature": 0.7,
            "stream": True,
        }
        async with httpx.AsyncClient(timeout=90) as client:
            async with client.stream(
                "POST",
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    value = line[6:]
                    if value == "[DONE]":
                        break
                    data = json.loads(value)
                    content = data["choices"][0]["delta"].get("content")
                    if content:
                        yield content

    async def generate_plan(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
    ) -> ScriptPlan:
        knowledge_block = (
            f"\n\n{KNOWLEDGE_INSTRUCTIONS}\n\n代理知识库参考资料：\n{knowledge_context}"
            if knowledge_context
            else ""
        )
        content = await self._completion(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                *[
                    {
                        "role": str(item.get("role", "user")),
                        "content": str(item.get("content", "")),
                    }
                    for item in history[-20:]
                ],
                {
                    "role": "user",
                    "content": (
                        f"选题：{topic_title}\n要求：{message}{knowledge_block}"
                        "\n请输出视频方案 JSON。"
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        return _parse_script_plan(content)

    async def generate_reply_suggestions(
        self,
        content: str,
        video_context: str = "",
    ) -> list[str]:
        output = await self._completion(
            [
                {
                    "role": "system",
                    "content": (
                        "你是品牌短视频评论运营助手。生成三条简洁、礼貌、不同语气的回复建议。"
                        "不承诺未确认的优惠、赔偿或事实。只输出 JSON："
                        '{"suggestions":["回复1","回复2","回复3"]}'
                    ),
                },
                {
                    "role": "user",
                    "content": f"视频背景：{video_context}\n用户评论：{content}",
                },
            ],
            response_format={"type": "json_object"},
        )
        data = json.loads(output)
        suggestions = data.get("suggestions", [])
        if not isinstance(suggestions, list) or len(suggestions) < 3:
            raise ValueError("模型回复建议数量不足")
        return [str(item)[:500] for item in suggestions[:3]]

    async def analyze_sentiment(self, content: str) -> str:
        output = await self._completion(
            [
                {
                    "role": "system",
                    "content": (
                        "判断评论情绪，只输出 JSON："
                        '{"sentiment":"positive|neutral|negative"}。'
                    ),
                },
                {"role": "user", "content": content},
            ],
            response_format={"type": "json_object"},
        )
        sentiment = str(json.loads(output).get("sentiment", "neutral"))
        return sentiment if sentiment in {"positive", "neutral", "negative"} else "neutral"


def get_llm_provider() -> BaseLLMProvider:
    if settings.llm_provider == "mock":
        return MockLLMProvider()
    if settings.llm_provider == "qwen":
        return QwenLLMProvider()
    raise LLMNotConfigured("大模型服务尚未启用")
