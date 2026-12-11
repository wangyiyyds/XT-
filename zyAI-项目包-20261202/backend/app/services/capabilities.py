from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from app.config import settings


def _ffmpeg_available() -> bool:
    candidate = Path(settings.ffmpeg_path)
    return candidate.is_file() if candidate.is_absolute() else shutil.which(settings.ffmpeg_path) is not None


def _missing(fields: dict[str, str]) -> list[str]:
    return [name for name, value in fields.items() if not value]


def _browser_missing() -> list[str]:
    if not settings.browser_enabled:
        return ["BROWSER_ENABLED"]
    import importlib.util

    if importlib.util.find_spec("playwright") is None:
        return ["playwright 未安装（pip install playwright）"]
    return []


def _platform_capabilities(
    *,
    browser_ready: bool,
    douyin_configured: bool,
    douyin_missing: list[str],
    kuaishou_configured: bool,
    kuaishou_missing: list[str],
    wechat_official: bool,
    wechat_missing: list[str],
) -> dict[str, Any]:
    """浏览器扫码模式就绪时四平台都走 browser_qr 自动发布；未就绪时维持官方/手动语义，
    小红书仅在 browser 模式出现（官方开放平台个人不可申请）。"""
    browser_missing = _browser_missing()

    def browser_entry(official_ready: bool, official: dict[str, Any]) -> dict[str, Any]:
        if not browser_ready:
            return official
        # configured 必须一并覆盖：浏览器扫码不需要官方密钥，沿用官方凭证判据会让
        # 明明可用的扫码平台在前端永远"待填密钥"、永远不计入"N/4 平台可用"（2026-12-10 反馈）。
        return {
            **official,
            "mode": "browser_qr",
            "configured": True,
            "auto_publish": True,
            "missing": browser_missing,
        }

    return {
        "douyin": browser_entry(
            douyin_configured,
            {
                "mode": "oauth",
                "configured": douyin_configured,
                "auto_publish": douyin_configured,
                "comments": douyin_configured,
                "messages": False,
                "missing": douyin_missing,
            },
        ),
        "kuaishou": browser_entry(
            kuaishou_configured,
            {
                "mode": "oauth",
                "configured": kuaishou_configured,
                "auto_publish": kuaishou_configured,
                "comments": bool(
                    kuaishou_configured
                    and settings.kuaishou_comment_list_path
                    and settings.kuaishou_comment_reply_path
                ),
                "messages": False,
                "missing": kuaishou_missing,
            },
        ),
        # 官方凭证可用时官方优先；否则 browser 就绪走 browser_qr；再否则维持手动交接
        "wechat": (
            {
                "mode": "official",
                "configured": True,
                "auto_publish": True,
                "comments": False,
                "messages": False,
                "missing": [],
            }
            if wechat_official
            else browser_entry(
                False,
                {
                    "mode": "manual",
                    "configured": True,
                    "auto_publish": False,
                    "comments": False,
                    "messages": False,
                    "missing": wechat_missing,
                },
            )
        ),
        "xiaohongshu": {
            "mode": "browser_qr" if browser_ready else "manual",
            "configured": True,
            "auto_publish": browser_ready,
            "comments": False,
            "messages": False,
            "missing": browser_missing,
        },
    }


def get_capabilities() -> dict[str, Any]:
    sms_configured = settings.sms_provider == "console" or (
        settings.sms_provider == "aliyun"
        and all(
            (
                settings.sms_access_key,
                settings.sms_secret_key,
                settings.sms_sign_name,
                settings.sms_template_code,
            )
        )
    )
    llm_configured = (
        settings.llm_provider == "mock"
        or (settings.llm_provider == "qwen" and bool(settings.llm_api_key))
        or (settings.llm_provider == "deepseek" and bool(settings.deepseek_api_key))
    )
    tts_configured = settings.tts_provider == "aliyun" and all(
        (settings.tts_access_key, settings.tts_secret_key, settings.tts_app_key)
    )
    stock_configured = settings.stock_provider == "pexels" and bool(settings.stock_api_key)
    storage_configured = settings.storage_provider == "local" or (
        settings.storage_provider == "oss"
        and all(
            (
                settings.oss_access_key,
                settings.oss_secret_key,
                settings.oss_bucket,
                settings.oss_region,
            )
        )
    )
    ffmpeg_configured = _ffmpeg_available()
    browser_ready = settings.browser_enabled and not _browser_missing()

    douyin_configured = all(
        (
            settings.douyin_client_key,
            settings.douyin_client_secret,
            settings.douyin_redirect_uri,
        )
    )
    kuaishou_configured = all(
        (
            settings.kuaishou_app_id,
            settings.kuaishou_app_secret,
            settings.kuaishou_redirect_uri,
        )
    )
    wechat_official = settings.wechat_publish_mode == "official" and all(
        (
            settings.wechat_app_id,
            settings.wechat_app_secret,
            settings.wechat_api_base,
            settings.wechat_access_token,
        )
    )
    sms_missing = (
        _missing(
            {
                "SMS_ACCESS_KEY": settings.sms_access_key,
                "SMS_SECRET_KEY": settings.sms_secret_key,
                "SMS_SIGN_NAME": settings.sms_sign_name,
                "SMS_TEMPLATE_CODE": settings.sms_template_code,
            }
        )
        if settings.sms_provider == "aliyun"
        else []
    )
    tts_missing = _missing(
        {
            "TTS_ACCESS_KEY": settings.tts_access_key,
            "TTS_SECRET_KEY": settings.tts_secret_key,
            "TTS_APP_KEY": settings.tts_app_key,
        }
    )
    stock_missing = _missing({"STOCK_API_KEY": settings.stock_api_key})
    storage_missing = (
        _missing(
            {
                "OSS_ACCESS_KEY": settings.oss_access_key,
                "OSS_SECRET_KEY": settings.oss_secret_key,
                "OSS_BUCKET": settings.oss_bucket,
                "OSS_REGION": settings.oss_region,
            }
        )
        if settings.storage_provider == "oss"
        else []
    )
    classic_missing = [
        *tts_missing,
        *stock_missing,
        *storage_missing,
        *([] if ffmpeg_configured else ["FFMPEG_PATH"]),
    ]
    classic_configured = not classic_missing
    provider_shared_missing = [
        *storage_missing,
        *([] if ffmpeg_configured else ["FFMPEG_PATH"]),
    ]
    seedance_missing = [
        *(["SEEDANCE_API_KEY"] if not settings.seedance_api_key else []),
        *provider_shared_missing,
    ]
    gemini_missing = [
        *(["GEMINI_API_KEY"] if not settings.gemini_api_key else []),
        *provider_shared_missing,
    ]
    happyhorse_key = settings.happyhorse_api_key or settings.llm_api_key
    happyhorse_missing = [
        *(["HAPPYHORSE_API_KEY（或 LLM_API_KEY）"] if not happyhorse_key else []),
        *provider_shared_missing,
    ]
    # 火山数字人：AK/SK + 语音合成（豆包 VOLC_TTS_API_KEY 或阿里云 TTS 任一）
    # + 公网存储（火山要拉取音频 URL）+ FFmpeg（concat）
    volc_tts_ready = bool(settings.volc_tts_api_key) or tts_configured
    volc_missing = [
        *(
            []
            if settings.volc_avatar_configured
            else ["VOLC_ACCESS_KEY", "VOLC_SECRET_KEY"]
        ),
        *(
            []
            if volc_tts_ready
            else ["VOLC_TTS_API_KEY（豆包语音，或改用阿里云 TTS 三件套）"]
        ),
        *storage_missing,
        *([] if ffmpeg_configured else ["FFMPEG_PATH"]),
    ]
    video_providers = [
        {
            "id": "classic",
            "label": "经典智能合成",
            "model": "阿里云 TTS + 素材匹配 + FFmpeg",
            "mode": "full_script",
            "configured": classic_configured,
            "state": "available" if classic_configured else "needs_configuration",
            "is_preview": False,
            "availability": "available" if classic_configured else "needs_configuration",
            "missing": classic_missing,
            "aspect_ratios": ["9:16"],
            "durations": [],
            "requires_paid_confirmation": False,
            "estimated_usd_per_second": None,
            "note": "按完整分镜生成长视频，保留现有稳定链路。",
        },
        {
            "id": "seedance_2",
            "label": "Seedance 2.0",
            "model": settings.seedance_model,
            "mode": "ai_clip",
            "configured": not seedance_missing,
            "state": "available" if not seedance_missing else "needs_configuration",
            "is_preview": False,
            "availability": "available" if not seedance_missing else "needs_configuration",
            "missing": seedance_missing,
            "aspect_ratios": ["9:16", "16:9"],
            "durations": [5, 10, 15],
            "requires_paid_confirmation": True,
            "estimated_usd_per_second": None,
            "note": "火山方舟短片模型；费用以账号实际账单为准。",
        },
        {
            "id": "gemini_omni",
            "label": "Gemini Omni",
            "model": settings.gemini_video_model,
            "mode": "ai_clip",
            "configured": not gemini_missing,
            "state": "available" if not gemini_missing else "needs_configuration",
            "is_preview": True,
            "availability": "available" if not gemini_missing else "needs_configuration",
            "missing": gemini_missing,
            "aspect_ratios": ["9:16", "16:9"],
            "durations": [5, 8, 10],
            "requires_paid_confirmation": True,
            "estimated_usd_per_second": settings.gemini_estimated_usd_per_second,
            "note": "Google 预览模型，720p/24fps；付费请求需逐次确认。",
        },
        {
            "id": "happyhorse",
            "label": "HappyHorse",
            "model": settings.happyhorse_model,
            "mode": "ai_clip",
            "configured": not happyhorse_missing,
            "state": "available" if not happyhorse_missing else "needs_configuration",
            "is_preview": False,
            "availability": "available" if not happyhorse_missing else "needs_configuration",
            "missing": happyhorse_missing,
            "aspect_ratios": ["9:16", "16:9"],
            "durations": [5, 10, 15],
            "requires_paid_confirmation": True,
            "estimated_usd_per_second": None,
            "note": "阿里云百炼短片模型；费用以账号实际账单为准。",
        },
        {
            "id": "volc_avatar",
            "label": "火山数字人",
            "model": f"realman_avatar:{settings.volc_avatar_resource_id}",
            "mode": "full_script",
            "configured": not volc_missing,
            "state": "available" if not volc_missing else "needs_configuration",
            "is_preview": False,
            "availability": "available" if not volc_missing else "needs_configuration",
            "missing": volc_missing,
            "aspect_ratios": ["9:16"],
            "durations": [],
            "requires_paid_confirmation": True,
            "estimated_usd_per_second": None,
            "auto_generate": settings.volc_avatar_auto,
            "note": "文案确认后自动合成数字人口播视频；音频需公网可达（OSS），费用以火山账单为准。",
        },
    ]
    douyin_missing = _missing(
        {
            "DOUYIN_CLIENT_KEY": settings.douyin_client_key,
            "DOUYIN_CLIENT_SECRET": settings.douyin_client_secret,
            "DOUYIN_REDIRECT_URI": settings.douyin_redirect_uri,
        }
    )
    kuaishou_missing = _missing(
        {
            "KUAISHOU_APP_ID": settings.kuaishou_app_id,
            "KUAISHOU_APP_SECRET": settings.kuaishou_app_secret,
            "KUAISHOU_REDIRECT_URI": settings.kuaishou_redirect_uri,
        }
    )
    wechat_missing = (
        _missing(
            {
                "WECHAT_APP_ID": settings.wechat_app_id,
                "WECHAT_APP_SECRET": settings.wechat_app_secret,
                "WECHAT_API_BASE": settings.wechat_api_base,
                "WECHAT_ACCESS_TOKEN": settings.wechat_access_token,
                "WECHAT_UPLOAD_PATH": settings.wechat_upload_path,
                "WECHAT_PUBLISH_PATH": settings.wechat_publish_path,
            }
        )
        if settings.wechat_publish_mode == "official"
        else []
    )
    lexiang_missing = _missing(
        {
            "LEXIANG_APP_KEY": settings.lexiang_app_key,
            "LEXIANG_APP_SECRET": settings.lexiang_app_secret,
        }
    )
    vector_missing = _missing(
        {
            "MILVUS_URI": settings.milvus_uri,
            "EMBEDDING_API_KEY（或 LLM_API_KEY）": (
                ""
                if settings.embedding_provider == "mock"
                else settings.embedding_api_key_resolved
            ),
        }
    )

    return {
        "environment": settings.environment,
        "task_mode": settings.task_mode,
        "sms": {
            "provider": settings.sms_provider,
            "mode": "demo" if settings.sms_provider == "console" else "live",
            "configured": sms_configured,
            "missing": sms_missing,
        },
        "llm": {
            "provider": settings.llm_provider,
            "mode": "demo" if settings.llm_provider == "mock" else "live",
            "configured": llm_configured,
            "missing": ["LLM_API_KEY"] if settings.llm_provider == "qwen" and not llm_configured else [],
        },
        "tts": {
            "provider": settings.tts_provider,
            "mode": "live",
            "configured": tts_configured,
            "missing": tts_missing,
        },
        "stock": {
            "provider": settings.stock_provider,
            "mode": "live",
            "configured": stock_configured,
            "missing": stock_missing,
        },
        "storage": {
            "provider": settings.storage_provider,
            "mode": "local" if settings.storage_provider == "local" else "live",
            "configured": storage_configured,
            "missing": storage_missing,
        },
        "ffmpeg": {
            "provider": "ffmpeg",
            "mode": "local",
            "configured": ffmpeg_configured,
            "missing": [] if ffmpeg_configured else ["FFMPEG_PATH"],
        },
        "video": {
            "mode": "live",
            "configured": any(item["configured"] for item in video_providers),
            "default_provider": settings.video_default_provider,
            "providers": video_providers,
            "components": {
                "tts": tts_configured,
                "stock": stock_configured,
                "storage": storage_configured,
                "ffmpeg": ffmpeg_configured,
                "queue": settings.task_mode in {"inline", "celery"},
            },
            "missing": classic_missing,
        },
        "platforms": _platform_capabilities(
            browser_ready=browser_ready,
            douyin_configured=douyin_configured,
            douyin_missing=douyin_missing,
            kuaishou_configured=kuaishou_configured,
            kuaishou_missing=kuaishou_missing,
            wechat_official=wechat_official,
            wechat_missing=wechat_missing,
        ),
        "knowledge": {
            "lexiang": {
                "mode": "openapi",
                "configured": settings.lexiang_configured,
                "missing": lexiang_missing,
            },
            "vector": {
                "mode": settings.embedding_provider,
                "configured": settings.vector_ready,
                "model": settings.embedding_model,
                "dimensions": settings.embedding_dimensions,
                "collection": settings.milvus_collection,
                "missing": vector_missing,
            },
        },
    }
