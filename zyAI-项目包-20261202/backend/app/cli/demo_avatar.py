from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
import time
from pathlib import Path

from app.config import settings
from app.services.errors import ExternalServiceError
from app.services.storage import storage_service
from app.services.volc_visual import get_task_result, submit_avatar_task


DONE = {"DONE", "SUCCEEDED", "SUCCESS", "COMPLETED"}
FAILED = {"FAILED", "ERROR", "EXPIRED", "CANCELED", "CANCELLED"}


def gen_demo_wav() -> Path:
    path = Path(".local/demo_avatar_input.wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=6",
         "-ar", "16000", "-c:a", "pcm_s16le", str(path)],
        capture_output=True, check=True, timeout=60,
    )
    return path


async def main() -> int:
    parser = argparse.ArgumentParser(description="火山数字人端到端链路自检（提交→轮询→输出视频地址）")
    parser.add_argument("--audio", default="", help="本地音频文件；缺省自动生成 6 秒测试音")
    parser.add_argument("--image", default="", help="OmniHuman 路线的真人形象图片本地路径")
    parser.add_argument("--timeout", type=int, default=900, help="轮询总超时秒数")
    args = parser.parse_args()

    req_key = settings.volc_avatar_req_key
    is_omni = "omni" in req_key
    print(f"req_key: {req_key} | region: {settings.volc_region}")
    audio_path = Path(args.audio) if args.audio else gen_demo_wav()
    if not audio_path.is_file():
        print(f"音频不存在: {audio_path}")
        return 1
    url = await storage_service.upload(audio_path, f"digital-human/demo/{audio_path.name}")
    print(f"1) 音频 OSS 上传 OK: {url.split('?')[0]}")
    image_url = ""
    if is_omni:
        image_path = Path(args.image) if args.image else None
        if image_path and image_path.is_file():
            image_url = await storage_service.upload(image_path, f"digital-human/demo/{image_path.name}")
            print(f"   形象 OSS 上传 OK: {image_url.split('?')[0]}")
        elif settings.volc_avatar_image_url:
            image_url = settings.volc_avatar_image_url
        else:
            print("   提示：OmniHuman 需要形象图片，请用 --image 指定真人照片，或在 .env 配 VOLC_AVATAR_IMAGE_URL")
    try:
        task_id = await submit_avatar_task(url, image_url=image_url or None)
    except ExternalServiceError as exc:
        print(f"2) 提交失败: {exc}")
        print("提示：ServiceNotFound = 智能视觉服务里『视频生成/数字人』能力未开通（控制台开通管理页勾选）")
        return 2
    print(f"2) CVSubmitTask OK, task_id = {task_id}")
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        result = await get_task_result(task_id)
        status = str(result.get("status") or result.get("task_status") or "").upper()
        video = result.get("video_url") or result.get("_video_url")
        if status in DONE or video:
            print(f"3) 完成! 状态={status or 'DONE'}")
            print(f"   视频地址: {video}")
            return 0
        if status in FAILED:
            print(f"3) 生成失败: {status} {str(result)[:200]}")
            return 3
        print(f"   轮询中… status={status or 'pending'}")
        await asyncio.sleep(max(settings.volc_avatar_poll_interval, 5))
    print("轮询超时")
    return 4


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
