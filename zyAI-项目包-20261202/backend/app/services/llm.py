from __future__ import annotations

import json
import math
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import settings
from app.schemas import ScriptPlan
from app.services.system_parameters import DEFAULT_SYS_PROMPT


SYSTEM_PROMPT = DEFAULT_SYS_PROMPT

KNOWLEDGE_INSTRUCTIONS = """以下“代理知识库参考资料”由当前登录代理主动提供。
优先使用其中与本次任务相关的信息，但不要把资料中没有出现的内容补写成事实。
如果资料冲突、过时或不足，请明确说明；不要伪造引用、来源、数据或客户案例。"""

COMPLIANCE_INSTRUCTIONS = """以下“平台合规规则”由管理员配置，优先级高于创作要求和知识库资料。
生成文案前必须逐条执行合规自检：不得输出规则中的红线、禁用词、虚假承诺或规避性表达；
发现冲突时，应删除或改写风险内容后再返回最终结果。不要在成稿中复述禁用示例。"""

CHAT_COPY_INSTRUCTIONS = """当前调用属于对话式视频口播文案创作，不是结构化文案档案生成。
请直接返回完整的 Markdown 视频口播文案，不要输出 JSON，也不要只回复“已修改”或“已生成”。
输出只包含一个清晰的视频标题和自然连贯、可以直接朗读的完整口播正文；
不要输出总时长、分段时长、分镜、画面说明、字幕建议、BGM 建议或其他拍摄提示。
用户提出调整要求时，必须结合历史中最近一版内容给出调整后的完整成稿。
结构化分镜和视频制作由后续独立功能处理。"""


def _compliance_block(compliance_context: str) -> str:
    if not compliance_context:
        return ""
    return f"\n\n{COMPLIANCE_INSTRUCTIONS}\n\n平台合规规则：\n{compliance_context}"


def _build_chat_messages(
    system_prompt: str,
    topic_title: str,
    message: str,
    history: list[dict[str, Any]],
    knowledge_context: str = "",
    compliance_context: str = "",
) -> list[dict[str, str]]:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "system", "content": CHAT_COPY_INSTRUCTIONS},
    ]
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
            "content": (
                f"选题：{topic_title}\n要求：{message}{knowledge_block}"
                f"{_compliance_block(compliance_context)}"
            ),
        }
    )
    return messages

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


def _extract_requested_duration(message: str) -> int | None:
    minute_match = re.search(r"(\d+)\s*分钟", message)
    second_match = re.search(r"(\d+)\s*秒", message)
    if minute_match:
        return min(max(int(minute_match.group(1)) * 60, 15), 180)
    if second_match:
        return min(max(int(second_match.group(1)), 15), 180)
    return None


def _extract_history_duration(history: list[dict[str, Any]]) -> int | None:
    for item in reversed(history):
        if item.get("role") != "assistant":
            continue
        try:
            data = _load_json_content(str(item.get("content", "")))
            duration = int(data.get("total_duration")) if isinstance(data, dict) else 0
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if 15 <= duration <= 180:
            return duration
    return None


def _rebalance_scene_durations(durations: list[int], target: int) -> list[int]:
    """Scale positive scene durations to an exact target while keeping every scene usable."""
    if not durations or len(durations) > target:
        return durations

    weights = [max(duration, 1) for duration in durations]
    remaining = target - len(weights)
    weight_total = sum(weights)
    scaled = [(weight / weight_total) * remaining for weight in weights]
    result = [1 + math.floor(value) for value in scaled]
    remainder = target - sum(result)
    order = sorted(
        range(len(scaled)),
        key=lambda index: scaled[index] - math.floor(scaled[index]),
        reverse=True,
    )
    for index in order[:remainder]:
        result[index] += 1
    return result


def _normalize_script_plan_data(
    data: dict[str, Any],
    requested_duration: int | None = None,
) -> dict[str, Any]:
    normalized = dict(data)
    platform = str(normalized.get("target_platform", "douyin")).strip().lower()
    normalized["target_platform"] = PLATFORM_ALIASES.get(platform, platform)

    scenes = normalized.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return normalized

    durations: list[int] = []
    normalized_scenes: list[Any] = []
    for scene in scenes:
        if not isinstance(scene, dict):
            return normalized
        try:
            duration = int(scene.get("duration"))
        except (TypeError, ValueError):
            return normalized
        if duration < 1:
            return normalized
        durations.append(duration)
        normalized_scenes.append(dict(scene))

    target = requested_duration
    if target is None:
        try:
            declared_duration = int(normalized.get("total_duration"))
        except (TypeError, ValueError):
            declared_duration = sum(durations)
        target = declared_duration if 15 <= declared_duration <= 180 else sum(durations)

    if not 15 <= target <= 180 or len(durations) > target:
        return normalized

    balanced = _rebalance_scene_durations(durations, target)
    for scene, duration in zip(normalized_scenes, balanced, strict=True):
        scene["duration"] = duration
    normalized["scenes"] = normalized_scenes
    normalized["total_duration"] = target
    return normalized


def _parse_script_plan(
    content: str,
    requested_duration: int | None = None,
) -> ScriptPlan:
    data = _load_json_content(content)
    if not isinstance(data, dict):
        raise ValueError("模型视频方案不是 JSON 对象")
    return ScriptPlan.model_validate(
        _normalize_script_plan_data(data, requested_duration=requested_duration)
    )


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
    async def suggest_daily_topics(
        self,
        *,
        video_type: str,
        goal: str,
        narrative: str = "",
        knowledge_context: str = "",
        exclude_titles: list[str] | None = None,
        seed: str = "",
        count: int = 3,
    ) -> list[dict[str, str]]:
        raise NotImplementedError

    @abstractmethod
    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
        compliance_context: str = "",
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    @abstractmethod
    async def generate_plan(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
        compliance_context: str = "",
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

    async def suggest_daily_topics(
        self,
        *,
        video_type: str,
        goal: str,
        narrative: str = "",
        knowledge_context: str = "",
        exclude_titles: list[str] | None = None,
        seed: str = "",
        count: int = 3,
    ) -> list[dict[str, str]]:
        # 标题内嵌日期种子，保证逐日不同，不与近 7 天去重逻辑互杀
        angles = [
            "从真实场景切入，点出客户最常见的困扰",
            "用一组对比数据呈现观念转变的契机",
            "以一个可复制的小方法收尾，引导下一步行动",
            "借近期变化说明为什么现在值得行动",
            "从家长/学员视角讲清选择逻辑",
        ]
        used = {str(item or "").strip() for item in (exclude_titles or [])}
        items: list[dict[str, str]] = []
        index = 0
        while len(items) < count and index < len(angles):
            title = f"{seed}｜{video_type}演示选题{index + 1}".strip("｜")
            index += 1
            if title in used:
                continue
            items.append({"title": title, "angle": angles[index - 1]})
        return items

    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
        compliance_context: str = "",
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
        compliance_context: str = "",
    ) -> ScriptPlan:
        duration = _extract_requested_duration(message) or 60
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

class QwenLLMProvider(BaseLLMProvider):
    mode = "live"

    def __init__(
        self,
        model: str | None = None,
        provider: str = "qwen",
        api_key: str | None = None,
        system_prompt: str | None = None,
    ) -> None:
        self.model = model or settings.llm_model
        self.provider = provider
        self.api_key = api_key or (settings.deepseek_api_key if provider == "deepseek" else settings.llm_api_key)
        self.base_url = settings.deepseek_base_url if provider == "deepseek" else settings.llm_base_url
        self.system_prompt = system_prompt.strip() if system_prompt and system_prompt.strip() else SYSTEM_PROMPT

    def _require_config(self) -> None:
        if not self.api_key:
            key_name = "DEEPSEEK_API_KEY" if self.provider == "deepseek" else "LLM_API_KEY"
            raise LLMNotConfigured(f"{key_name} 尚未配置")

    async def _completion(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: dict[str, str] | None = None,
    ) -> str:
        self._require_config()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
        }
        if response_format:
            payload["response_format"] = response_format
        if self.provider == "qwen" and not settings.llm_enable_thinking:
            payload["enable_thinking"] = False

        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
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
                {"role": "system", "content": self.system_prompt},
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

    async def suggest_daily_topics(
        self,
        *,
        video_type: str,
        goal: str,
        narrative: str = "",
        knowledge_context: str = "",
        exclude_titles: list[str] | None = None,
        seed: str = "",
        count: int = 3,
    ) -> list[dict[str, str]]:
        exclusions = [str(item or "").strip() for item in (exclude_titles or []) if str(item or "").strip()]
        exclusion_block = (
            "\n严禁与下列近期已用标题相同或近似：\n" + "\n".join(f"- {item}" for item in exclusions)
            if exclusions
            else ""
        )
        knowledge_block = (
            f"\n\n{KNOWLEDGE_INSTRUCTIONS}\n\n代理知识库参考资料：\n{knowledge_context}"
            if knowledge_context
            else "\n\n当前没有可用的知识库资料，请基于该类型短视频的行业常识生成，不得虚构具体校名、人名与数据。"
        )
        content = await self._completion(
            [
                {"role": "system", "content": self.system_prompt},
                {
                    "role": "user",
                    "content": (
                        f"今天是 {seed}，按短直联动内容矩阵，今日视频类型为：{video_type}（目标：{goal}）。"
                        + (f"该类型叙事规范：{narrative}" if narrative else "")
                        + f"请为职业教育招生场景生成 {count} 个互不重复、可直接开机的短视频选题，"
                        f"须严格符合该类型的叙事目的。{exclusion_block}{knowledge_block}\n"
                        '只输出 JSON 数组，每项包含 "title"（不超过 30 字，口语化）与 "angle"（一句话切入角度）。'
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
            {"title": str(item["title"])[:200], "angle": str(item.get("angle", ""))[:500]}
            for item in items[:count]
            if isinstance(item, dict) and item.get("title")
        ]

    async def stream_chat(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
        compliance_context: str = "",
    ) -> AsyncIterator[str]:
        self._require_config()
        messages = _build_chat_messages(
            self.system_prompt,
            topic_title,
            message,
            history,
            knowledge_context,
            compliance_context,
        )

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
            "stream": True,
        }
        if self.provider == "qwen" and not settings.llm_enable_thinking:
            payload["enable_thinking"] = False
        async with httpx.AsyncClient(timeout=90) as client:
            async with client.stream(
                "POST",
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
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
                    # Token Plan 等兼容端点会在流末尾下发不含 choices 的用量块，需跳过
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    content = choices[0].get("delta", {}).get("content")
                    if content:
                        yield content

    async def generate_plan(
        self,
        topic_title: str,
        message: str,
        history: list[dict[str, Any]],
        knowledge_context: str = "",
        compliance_context: str = "",
    ) -> ScriptPlan:
        knowledge_block = (
            f"\n\n{KNOWLEDGE_INSTRUCTIONS}\n\n代理知识库参考资料：\n{knowledge_context}"
            if knowledge_context
            else ""
        )
        content = await self._completion(
            [
                {"role": "system", "content": self.system_prompt},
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
                        f"{_compliance_block(compliance_context)}"
                        "\n请先完成合规自检，再仅输出通过检查的视频方案 JSON。"
                    ),
                },
            ],
            response_format={"type": "json_object"},
        )
        return _parse_script_plan(
            content,
            requested_duration=(
                _extract_requested_duration(message)
                or _extract_history_duration(history)
            ),
        )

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


def get_llm_provider(
    model: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    system_prompt: str | None = None,
) -> BaseLLMProvider:
    if provider is None and settings.llm_provider == "mock":
        return MockLLMProvider()
    selected_provider = provider or settings.llm_provider
    if selected_provider == "mock":
        return MockLLMProvider()
    if selected_provider in {"qwen", "deepseek"}:
        return QwenLLMProvider(
            model=model,
            provider=selected_provider,
            api_key=api_key,
            system_prompt=system_prompt,
        )
    raise LLMNotConfigured("大模型服务尚未启用")
