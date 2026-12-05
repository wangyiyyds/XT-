from __future__ import annotations

import asyncio
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.config import settings
from app.schemas import ScriptPlan
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.stock import stock_service
from app.services.storage import storage_service
from app.services.tts import tts_service


ProgressCallback = Callable[[int], Awaitable[None]]


def _srt_time(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},000"


class VideoService:
    def _ffmpeg_executable(self) -> str:
        candidate = Path(settings.ffmpeg_path)
        executable = str(candidate) if candidate.is_absolute() else shutil.which(settings.ffmpeg_path)
        if not executable:
            raise IntegrationNotConfigured("FFmpeg 未安装或 FFMPEG_PATH 不正确")
        return executable

    @staticmethod
    def _run(command: list[str], cwd: Path) -> None:
        process = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if process.returncode != 0:
            detail = process.stderr[-1600:].strip()
            raise ExternalServiceError(f"FFmpeg 合成失败：{detail}")

    async def generate(
        self,
        task_id: int,
        plan: ScriptPlan,
        *,
        voice_type: str,
        on_progress: ProgressCallback,
    ) -> dict[str, str]:
        ffmpeg = self._ffmpeg_executable()
        work_root = settings.resolve_project_path(settings.video_work_root)
        work_dir = work_root / str(task_id)
        if work_dir.exists():
            await asyncio.to_thread(shutil.rmtree, work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)

        scene_files: list[Path] = []
        scene_count = len(plan.scenes)
        for position, scene in enumerate(plan.scenes, start=1):
            audio_path = work_dir / f"scene-{position}.mp3"
            image_path = work_dir / f"scene-{position}.image"
            subtitle_path = work_dir / f"scene-{position}.srt"
            scene_path = work_dir / f"scene-{position}.mp4"

            audio = await tts_service.synthesize(scene.narration, voice_type)
            image = await stock_service.get_portrait_image(scene.visual_description)
            audio_path.write_bytes(audio)
            image_path.write_bytes(image)
            subtitle_path.write_text(
                "1\n"
                f"{_srt_time(0)} --> {_srt_time(scene.duration)}\n"
                f"{scene.text_overlay}\n",
                encoding="utf-8",
            )

            video_filter = (
                "scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,"
                f"subtitles={subtitle_path.name}:"
                "force_style='FontName=Noto Sans CJK SC,FontSize=24,"
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,"
                "BorderStyle=3,Outline=1,Shadow=0,MarginV=150,Alignment=2'"
            )
            command = [
                ffmpeg,
                "-y",
                "-loop",
                "1",
                "-i",
                image_path.name,
                "-i",
                audio_path.name,
                "-t",
                str(scene.duration),
                "-vf",
                video_filter,
                "-r",
                "30",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-ar",
                "44100",
                "-movflags",
                "+faststart",
                scene_path.name,
            ]
            await asyncio.to_thread(self._run, command, work_dir)
            scene_files.append(scene_path)
            await on_progress(10 + int(position / scene_count * 65))

        concat_path = work_dir / "concat.txt"
        concat_path.write_text(
            "\n".join(f"file '{path.name}'" for path in scene_files),
            encoding="utf-8",
        )
        narration_video = work_dir / "narration.mp4"
        await asyncio.to_thread(
            self._run,
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                concat_path.name,
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                narration_video.name,
            ],
            work_dir,
        )
        await on_progress(82)

        final_video = work_dir / "final.mp4"
        bgm_path = Path(settings.bgm_default_path) if settings.bgm_default_path else None
        if bgm_path and bgm_path.is_file():
            await asyncio.to_thread(
                self._run,
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    narration_video.name,
                    "-stream_loop",
                    "-1",
                    "-i",
                    str(bgm_path),
                    "-filter_complex",
                    "[1:a]volume=0.12[bgm];[0:a][bgm]amix=inputs=2:duration=first[a]",
                    "-map",
                    "0:v",
                    "-map",
                    "[a]",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    final_video.name,
                ],
                work_dir,
            )
        else:
            await asyncio.to_thread(shutil.copy2, narration_video, final_video)

        thumbnail = work_dir / "thumbnail.jpg"
        await asyncio.to_thread(
            self._run,
            [
                ffmpeg,
                "-y",
                "-ss",
                "1",
                "-i",
                final_video.name,
                "-frames:v",
                "1",
                "-q:v",
                "2",
                thumbnail.name,
            ],
            work_dir,
        )
        await on_progress(90)

        video_key = f"videos/{task_id}/final.mp4"
        thumbnail_key = f"videos/{task_id}/thumbnail.jpg"
        video_url = await storage_service.upload(final_video, video_key)
        thumbnail_url = await storage_service.upload(thumbnail, thumbnail_key)
        await on_progress(98)
        return {
            "video_url": video_url,
            "thumbnail_url": thumbnail_url,
            "video_object_key": video_key,
            "thumbnail_object_key": thumbnail_key,
        }

    async def publish_external(
        self,
        task_id: int,
        source_video: Path,
        *,
        on_progress: ProgressCallback,
    ) -> dict[str, str]:
        if not source_video.is_file():
            raise ExternalServiceError("供应商视频文件不存在")
        with source_video.open("rb") as source:
            header = source.read(12)
        if len(header) < 12 or header[4:8] != b"ftyp":
            raise ExternalServiceError("供应商返回的文件不是有效 MP4")

        ffmpeg = self._ffmpeg_executable()
        work_dir = source_video.parent
        final_video = work_dir / "final.mp4"
        if final_video.exists():
            final_video.unlink()
        await asyncio.to_thread(
            self._run,
            [
                ffmpeg,
                "-y",
                "-i",
                source_video.name,
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                final_video.name,
            ],
            work_dir,
        )
        thumbnail = work_dir / "thumbnail.jpg"
        await asyncio.to_thread(
            self._run,
            [
                ffmpeg,
                "-y",
                "-ss",
                "1",
                "-i",
                final_video.name,
                "-frames:v",
                "1",
                "-q:v",
                "2",
                thumbnail.name,
            ],
            work_dir,
        )
        await on_progress(90)
        video_key = f"videos/{task_id}/final.mp4"
        thumbnail_key = f"videos/{task_id}/thumbnail.jpg"
        video_url = await storage_service.upload(final_video, video_key)
        thumbnail_url = await storage_service.upload(thumbnail, thumbnail_key)
        await on_progress(98)
        return {
            "video_url": video_url,
            "thumbnail_url": thumbnail_url,
            "video_object_key": video_key,
            "thumbnail_object_key": thumbnail_key,
        }


video_service = VideoService()
