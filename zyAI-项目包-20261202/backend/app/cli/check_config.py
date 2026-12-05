from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from app.config import settings
from app.services.capabilities import get_capabilities


def _rows(capabilities: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [
        {"name": "短信", **capabilities["sms"]},
        {"name": "AI 文案", **capabilities["llm"]},
        {"name": "语音合成", **capabilities["tts"]},
        {"name": "素材检索", **capabilities["stock"]},
        {"name": "对象存储", **capabilities["storage"]},
        {"name": "FFmpeg", **capabilities["ffmpeg"]},
        {"name": "完整视频链路", **capabilities["video"]},
    ]
    rows.extend(
        {"name": f"平台/{platform}", **item}
        for platform, item in capabilities["platforms"].items()
    )
    return rows


def _security_issues() -> list[str]:
    issues: list[str] = []
    if "replace-with" in settings.jwt_secret:
        issues.append("JWT_SECRET 仍是示例值")
    if "replace-with" in settings.token_encryption_key:
        issues.append("TOKEN_ENCRYPTION_KEY 仍是示例值")
    if settings.is_production:
        if settings.sms_provider in {"console", "disabled"}:
            issues.append("生产环境 SMS_PROVIDER 应设置为 aliyun")
        if settings.llm_provider in {"mock", "disabled"}:
            issues.append("生产环境 LLM_PROVIDER 应设置为 qwen 或 deepseek")
        if not settings.content_only_mode and settings.task_mode != "celery":
            issues.append("启用异步视频链路时 TASK_MODE 应设置为 celery")
        if settings.auto_create_schema:
            issues.append("生产环境 AUTO_CREATE_SCHEMA 必须为 false")
        if not settings.refresh_cookie_secure:
            issues.append("HTTPS 生产环境 REFRESH_COOKIE_SECURE 应设置为 true")
        if settings.public_base_url.startswith("http://"):
            issues.append("生产环境 PUBLIC_BASE_URL 应使用 HTTPS")
        if not settings.webhook_secret and settings.wechat_publish_mode == "official":
            issues.append("视频号官方 Webhook 需要 WEBHOOK_SECRET")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="检查先霆招生获客系统外部服务配置，不输出密钥内容")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="任一生产必需能力未配置时返回非零退出码",
    )
    args = parser.parse_args()

    capabilities = get_capabilities()
    rows = _rows(capabilities)
    issues = _security_issues()
    payload = {
        "environment": settings.environment,
        "task_mode": settings.task_mode,
        "capabilities": rows,
        "security_issues": issues,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"先霆招生获客系统配置检查（{settings.environment} / {settings.task_mode}）")
        for row in rows:
            state = "就绪" if row.get("configured") else "待配置"
            missing = row.get("missing") or []
            suffix = f"；缺少 {', '.join(missing)}" if missing else ""
            print(f"- {row['name']}: {state}{suffix}")
        if issues:
            print("生产安全检查：")
            for issue in issues:
                print(f"- {issue}")

    required_names = {"短信", "AI 文案"}
    if not settings.content_only_mode:
        required_names.update({"完整视频链路", "平台/douyin", "平台/kuaishou"})
    required_ready = all(
        row.get("configured", False) for row in rows if row["name"] in required_names
    )
    return 1 if args.strict and (not required_ready or issues) else 0


if __name__ == "__main__":
    sys.exit(main())
