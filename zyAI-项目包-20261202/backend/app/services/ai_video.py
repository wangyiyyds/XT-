from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import secrets
import shutil
import subprocess
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import settings
from app.schemas import ScriptPlan
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.storage import storage_service
from app.services.tts import tts_service
from app.services.video import video_service
from app.services.volc_visual import VolcNetworkError, get_task_result, submit_avatar_task


ProgressCallback = Callable[[int], Awaitable[None]]
StateCallback = Callable[[dict[str, Any]], Awaitable[None]]

# 数字人口播音频上限（火山文档未明示，保守 5 分钟；超限报明确错误提示拆分文案）
MAX_AVATAR_AUDIO_SECONDS = 300


def _prompt(plan: ScriptPlan, duration: int, aspect_ratio: str) -> str:
    scene_lines = [
        f"{scene.index}. 画面：{scene.visual_description}；旁白意图：{scene.narration}"
        for scene in plan.scenes
    ]
    prompt = (
        f"生成一条 {duration} 秒、{aspect_ratio} 的品牌短视频。"
        f"主题：{plan.title}。画面连续、主体一致、运镜自然、无水印，"
        "不要生成无法确认授权的真人肖像、品牌商标或受版权保护角色。"
        "参考分镜：\n" + "\n".join(scene_lines)
    )
    return prompt[:6000]


def _find_value(payload: Any, keys: set[str]) -> Any:
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key in keys and value not in (None, ""):
                return value
        for value in payload.values():
            found = _find_value(value, keys)
            if found not in (None, ""):
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _find_value(value, keys)
            if found not in (None, ""):
                return found
    return None


def _safe_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
        message = _find_value(payload, {"message", "msg", "error_message"})
        if message:
            return str(message)[:500]
    except Exception:
        pass
    return response.text[:500] or f"HTTP {response.status_code}"


class AIVideoService:
    def _work_dir(self, task_id: int) -> Path:
        path = settings.resolve_project_path(settings.video_work_root) / str(task_id) / "ai"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _validate_download_url(url: str) -> None:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise ExternalServiceError("供应商返回了不安全的视频地址")
        try:
            address = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            return
        if not address.is_global:
            raise ExternalServiceError("供应商视频地址指向非公网主机")

    async def _download(
        self,
        url: str,
        destination: Path,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._validate_download_url(url)
        temp_path = destination.with_suffix(".download")
        total = 0
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(settings.ai_video_timeout),
                follow_redirects=False,
            ) as client:
                async with client.stream("GET", url, headers=headers) as response:
                    if response.status_code != 200:
                        raise ExternalServiceError(
                            f"视频下载失败：{_safe_message(response)}"
                        )
                    declared = response.headers.get("content-length")
                    if declared and int(declared) > settings.ai_video_max_bytes:
                        raise ExternalServiceError("供应商视频超过允许的文件大小")
                    with temp_path.open("wb") as output:
                        async for chunk in response.aiter_bytes(1024 * 1024):
                            total += len(chunk)
                            if total > settings.ai_video_max_bytes:
                                raise ExternalServiceError("供应商视频超过允许的文件大小")
                            output.write(chunk)
            if total < 12:
                raise ExternalServiceError("供应商返回的视频文件不完整")
            with temp_path.open("rb") as source:
                header = source.read(12)
            if header[4:8] != b"ftyp":
                raise ExternalServiceError("供应商返回的文件不是有效 MP4")
            temp_path.replace(destination)
        finally:
            if temp_path.exists():
                temp_path.unlink()

    async def _post_create(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        on_state: StateCallback,
    ) -> dict[str, Any]:
        request_hash = hashlib.sha256(
            json.dumps(
                payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        await on_state(
            {
                "provider_state": "posting",
                "provider_attempt_id": str(uuid.uuid4()),
                "provider_request_sha256": request_hash,
            }
        )
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(settings.ai_video_timeout),
                follow_redirects=False,
            ) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.RequestError as exc:
            await on_state({"provider_state": "create_outcome_unknown"})
            raise ExternalServiceError(
                "供应商创建结果未知，为避免重复扣费不会自动重试"
            ) from exc
        if response.status_code >= 400:
            await on_state({"provider_state": "create_rejected"})
            raise ExternalServiceError(
                f"供应商拒绝创建视频：{_safe_message(response)}"
            )
        try:
            return response.json()
        except ValueError as exc:
            await on_state({"provider_state": "create_outcome_unknown"})
            raise ExternalServiceError("供应商创建响应无法解析，禁止自动重放") from exc

    async def _poll_json(
        self,
        url: str,
        *,
        headers: dict[str, str],
        interval: int,
        status_keys: set[str],
        on_progress: ProgressCallback,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + settings.ai_video_timeout
        read_failures = 0
        while time.monotonic() < deadline:
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(min(settings.external_http_timeout, 60)),
                    follow_redirects=False,
                ) as client:
                    response = await client.get(url, headers=headers)
                if response.status_code >= 400:
                    raise ExternalServiceError(
                        f"查询供应商任务失败：{_safe_message(response)}"
                    )
                payload = response.json()
                read_failures = 0
            except (httpx.RequestError, ValueError, ExternalServiceError) as exc:
                read_failures += 1
                if read_failures >= 5:
                    raise ExternalServiceError("连续查询供应商任务失败") from exc
                await asyncio.sleep(min(interval, 15))
                continue

            status = str(_find_value(payload, status_keys) or "").upper()
            if status in {"SUCCEEDED", "SUCCESS", "COMPLETED", "DONE"}:
                return payload
            if status in {"FAILED", "ERROR", "CANCELED", "CANCELLED"}:
                message = _find_value(payload, {"message", "error_message", "msg"})
                raise ExternalServiceError(f"供应商视频生成失败：{message or status}")
            if status not in {
                "",
                "PENDING",
                "QUEUED",
                "RUNNING",
                "PROCESSING",
                "IN_PROGRESS",
            }:
                raise ExternalServiceError(f"供应商返回未知任务状态：{status}")
            await on_progress(45 if status in {"RUNNING", "PROCESSING", "IN_PROGRESS"} else 25)
            await asyncio.sleep(interval)
        raise ExternalServiceError("供应商视频生成超时")

    async def _seedance(
        self,
        prompt: str,
        aspect_ratio: str,
        duration: int,
        current: dict[str, Any],
        on_progress: ProgressCallback,
        on_state: StateCallback,
    ) -> tuple[str, dict[str, str] | None]:
        if not settings.seedance_api_key:
            raise IntegrationNotConfigured("Seedance 2.0 尚未配置 SEEDANCE_API_KEY")
        base = settings.seedance_base_url.rstrip("/")
        headers = {
            "Authorization": f"Bearer {settings.seedance_api_key}",
            "Content-Type": "application/json",
        }
        task_id = str(current.get("provider_task_id") or "")
        if not task_id:
            payload = {
                "model": settings.seedance_model,
                "content": [{"type": "text", "text": prompt}],
                "ratio": aspect_ratio,
                "duration": duration,
                "resolution": "720p",
                "watermark": False,
            }
            created = await self._post_create(
                f"{base}/contents/generations/tasks",
                headers=headers,
                payload=payload,
                on_state=on_state,
            )
            task_id = str(_find_value(created, {"id", "task_id"}) or "")
            if not task_id:
                await on_state({"provider_state": "create_outcome_unknown"})
                raise ExternalServiceError("Seedance 创建响应缺少任务编号，禁止自动重放")
            await on_state(
                {"provider_state": "provider_task_saved", "provider_task_id": task_id}
            )
        result = await self._poll_json(
            f"{base}/contents/generations/tasks/{task_id}",
            headers=headers,
            interval=settings.seedance_poll_interval,
            status_keys={"status", "task_status"},
            on_progress=on_progress,
        )
        video_url = str(_find_value(result, {"video_url"}) or "")
        if not video_url:
            raise ExternalServiceError("Seedance 成功响应中没有视频地址")
        return video_url, None

    async def _happyhorse(
        self,
        prompt: str,
        aspect_ratio: str,
        duration: int,
        current: dict[str, Any],
        on_progress: ProgressCallback,
        on_state: StateCallback,
    ) -> tuple[str, dict[str, str] | None]:
        api_key = settings.happyhorse_api_key or settings.llm_api_key
        if not api_key:
            raise IntegrationNotConfigured(
                "HappyHorse 尚未配置 HAPPYHORSE_API_KEY 或 LLM_API_KEY"
            )
        base = settings.happyhorse_base_url.rstrip("/")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        }
        task_id = str(current.get("provider_task_id") or "")
        if not task_id:
            payload = {
                "model": settings.happyhorse_model,
                "input": {"prompt": prompt},
                "parameters": {
                    "resolution": "720P",
                    "ratio": aspect_ratio,
                    "duration": duration,
                    "watermark": False,
                },
            }
            created = await self._post_create(
                f"{base}/services/aigc/video-generation/video-synthesis",
                headers=headers,
                payload=payload,
                on_state=on_state,
            )
            task_id = str(_find_value(created, {"task_id"}) or "")
            if not task_id:
                await on_state({"provider_state": "create_outcome_unknown"})
                raise ExternalServiceError("HappyHorse 创建响应缺少任务编号，禁止自动重放")
            await on_state(
                {"provider_state": "provider_task_saved", "provider_task_id": task_id}
            )
        result = await self._poll_json(
            f"{base}/tasks/{task_id}",
            headers=headers,
            interval=settings.happyhorse_poll_interval,
            status_keys={"task_status", "status"},
            on_progress=on_progress,
        )
        video_url = str(_find_value(result, {"video_url"}) or "")
        if not video_url:
            raise ExternalServiceError("HappyHorse 成功响应中没有视频地址")
        return video_url, None

    @staticmethod
    def _gemini_video_item(payload: Any) -> dict[str, Any] | None:
        if isinstance(payload, dict):
            if payload.get("type") == "video" and (
                payload.get("uri") or payload.get("data")
            ):
                return payload
            for value in payload.values():
                item = AIVideoService._gemini_video_item(value)
                if item:
                    return item
        elif isinstance(payload, list):
            for value in payload:
                item = AIVideoService._gemini_video_item(value)
                if item:
                    return item
        return None

    async def _gemini(
        self,
        prompt: str,
        aspect_ratio: str,
        current: dict[str, Any],
        destination: Path,
        on_state: StateCallback,
    ) -> Path:
        if not settings.gemini_api_key:
            raise IntegrationNotConfigured("Gemini Omni 尚未配置 GEMINI_API_KEY")
        base = settings.gemini_base_url.rstrip("/")
        headers = {
            "x-goog-api-key": settings.gemini_api_key,
            "Content-Type": "application/json",
        }
        interaction_id = str(current.get("provider_task_id") or "")
        if interaction_id:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(min(settings.external_http_timeout, 60)),
                follow_redirects=False,
            ) as client:
                response = await client.get(
                    f"{base}/interactions/{interaction_id}", headers=headers
                )
            if response.status_code >= 400:
                raise ExternalServiceError(
                    f"Gemini 查询任务失败：{_safe_message(response)}"
                )
            result = response.json()
        else:
            payload = {
                "model": settings.gemini_video_model,
                "input": prompt,
                "response_format": {
                    "type": "video",
                    "delivery": "uri",
                    "aspect_ratio": aspect_ratio,
                },
                "background": False,
                "stream": False,
                "store": False,
            }
            result = await self._post_create(
                f"{base}/interactions",
                headers=headers,
                payload=payload,
                on_state=on_state,
            )
            interaction_id = str(result.get("id") or "")
            if not interaction_id:
                await on_state({"provider_state": "create_outcome_unknown"})
                raise ExternalServiceError("Gemini 创建响应缺少交互编号，禁止自动重放")
            await on_state(
                {
                    "provider_state": "provider_task_saved",
                    "provider_task_id": interaction_id,
                }
            )
        item = self._gemini_video_item(result)
        if not item:
            raise ExternalServiceError("Gemini 响应中没有视频输出")
        if item.get("uri"):
            uri = str(item["uri"])
            parsed = urlsplit(uri)
            if parsed.hostname != "generativelanguage.googleapis.com":
                raise ExternalServiceError("Gemini 返回了非官方文件地址")
            download_suffix = ":download"
            if download_suffix in parsed.path:
                resource_path = parsed.path.split(download_suffix, 1)[0]
                deadline = time.monotonic() + settings.ai_video_timeout
                while time.monotonic() < deadline:
                    async with httpx.AsyncClient(
                        timeout=httpx.Timeout(min(settings.external_http_timeout, 60)),
                        follow_redirects=False,
                    ) as client:
                        file_response = await client.get(
                            f"https://generativelanguage.googleapis.com{resource_path}",
                            headers={"x-goog-api-key": settings.gemini_api_key},
                        )
                    if file_response.status_code >= 400:
                        raise ExternalServiceError(
                            f"Gemini 文件状态查询失败：{_safe_message(file_response)}"
                        )
                    file_payload = file_response.json()
                    file_state = _find_value(file_payload, {"state"})
                    if isinstance(file_state, dict):
                        file_state = file_state.get("name")
                    state_name = str(file_state or "").upper()
                    if state_name == "ACTIVE":
                        break
                    if state_name == "FAILED":
                        raise ExternalServiceError("Gemini 视频文件处理失败")
                    if state_name not in {"", "PENDING", "PROCESSING"}:
                        raise ExternalServiceError(
                            f"Gemini 返回未知文件状态：{state_name}"
                        )
                    await asyncio.sleep(5)
                else:
                    raise ExternalServiceError("Gemini 视频文件处理超时")
            await self._download(
                uri,
                destination,
                headers={"x-goog-api-key": settings.gemini_api_key},
            )
            return destination
        raw = str(item.get("data") or "")
        try:
            blob = base64.b64decode(raw, validate=True)
        except ValueError as exc:
            raise ExternalServiceError("Gemini 内嵌视频无法解码") from exc
        if not blob or len(blob) > settings.ai_video_max_bytes:
            raise ExternalServiceError("Gemini 内嵌视频大小异常")
        destination.write_bytes(blob)
        with destination.open("rb") as source:
            if source.read(12)[4:8] != b"ftyp":
                raise ExternalServiceError("Gemini 返回的文件不是有效 MP4")
        return destination

    @staticmethod
    def _ffprobe() -> str:
        candidate = Path(settings.ffmpeg_path)
        if candidate.is_file() and candidate.stem == "ffmpeg":
            return str(candidate.with_name("ffprobe"))
        found = shutil.which("ffprobe")
        if found:
            return found
        raise ExternalServiceError("未找到 ffprobe，无法校验数字人音频时长")

    @classmethod
    def _probe_duration(cls, path: Path) -> float:
        result = subprocess.run(
            [
                cls._ffprobe(),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                path.name,
            ],
            # cwd+纯 ASCII 相对文件名：ffmpeg 系工具在 Windows 上无法解码含中文的
            # argv 路径（Illegal byte sequence），classic 管线同样规避，勿改回绝对路径
            cwd=str(path.parent),
            capture_output=True,
            timeout=30,
            check=False,
        )
        # Windows 下 text=True 会按 GBK 解码含中文路径的输出而崩溃，必须显式 UTF-8
        stdout = result.stdout.decode("utf-8", "ignore").strip()
        try:
            return float(stdout)
        except ValueError as exc:
            stderr = result.stderr.decode("utf-8", "ignore")[:200]
            raise ExternalServiceError(
                f"数字人音频时长探测失败（ffprobe 退出码 {result.returncode}）：{stderr or stdout!r}"
            ) from exc

    def _ffmpeg_bin(self) -> str:
        candidate = Path(settings.ffmpeg_path)
        executable = (
            str(candidate)
            if candidate.is_absolute() and candidate.is_file()
            else shutil.which(settings.ffmpeg_path) or ""
        )
        if not executable:
            raise IntegrationNotConfigured("未找到 FFmpeg，无法合成数字人口播音频")
        return executable

    async def _tts_segment(self, text: str, voice_type: str) -> bytes:
        """数字人口播配音：优先豆包语音（与数字人同厂商），未配置则回退阿里云 NLS。"""
        if settings.volc_tts_api_key:
            from app.services.volc_tts import synthesize as volc_synthesize

            return await volc_synthesize(text)
        return await tts_service.synthesize(text, voice_type)

    async def _build_avatar_audio(self, plan: ScriptPlan, work_dir: Path) -> Path:
        """逐分镜 TTS（绕开单次长度限制）→ FFmpeg concat 为单条 wav。"""
        audio_dir = work_dir / "dh_audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        voice_type = settings.digital_human_voice_type or "female_warm"
        scene_files: list[Path] = []
        for position, scene in enumerate(plan.scenes, start=1):
            text = (scene.narration or "").strip()
            if not text:
                continue
            segment = audio_dir / f"scene-{position}.mp3"
            segment.write_bytes(await self._tts_segment(text, voice_type))
            scene_files.append(segment)
        if not scene_files:
            raise ExternalServiceError("文案没有可合成的口播内容")
        concat_list = audio_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{path.name}'" for path in scene_files),
            encoding="utf-8",
        )
        # 与 concat 的 cwd=audio_dir 保持一致：输出写到 audio_dir，
        # 否则 ffmpeg 按相对名落在 audio_dir，而调用方拿到的 work_dir 路径下无文件
        narration = audio_dir / "narration.wav"

        def _concat() -> None:
            try:
                subprocess.run(
                    [
                        self._ffmpeg_bin(),
                        "-y",
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        concat_list.name,
                        "-c:a",
                        "pcm_s16le",
                        "-ar",
                        "16000",
                        narration.name,
                    ],
                    cwd=audio_dir,
                    capture_output=True,
                    timeout=300,
                    check=True,
                )
            except subprocess.CalledProcessError as exc:
                stderr = (exc.stderr or b"").decode("utf-8", "ignore")[-300:]
                raise ExternalServiceError(f"口播音频拼接失败：{stderr}") from exc

        await asyncio.to_thread(_concat)
        duration = await asyncio.to_thread(self._probe_duration, narration)
        if duration > MAX_AVATAR_AUDIO_SECONDS:
            raise ExternalServiceError(
                f"口播音频约 {int(duration)} 秒，超过数字人单条上限 "
                f"{MAX_AVATAR_AUDIO_SECONDS} 秒，请拆分为多条文案"
            )
        return narration

    @staticmethod
    def _validate_public_audio_url(url: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ExternalServiceError("数字人素材必须是公网 http(s) 地址")
        if parsed.hostname in {"localhost"} or parsed.hostname.startswith("127."):
            raise ExternalServiceError(
                "存储返回了本机地址，火山无法拉取素材："
                "请将 STORAGE_PROVIDER 设为 oss 或把 PUBLIC_BASE_URL 配成公网域名"
            )
        try:
            address = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            return
        if not address.is_global:
            raise ExternalServiceError("存储返回了内网地址，火山无法拉取素材，请改用 OSS/公网域名")

    async def _stage_avatar_image(self, task_id: int) -> tuple[str, str | None]:
        """形象照片就位（方案 B）：本地路径 → 临时 public-read 直链；返回 (URL, 待删对象key)。

        未配置本地路径但配置了 VOLC_AVATAR_IMAGE_URL 时按用户给的稳定 URL 直传（不删）。
        """
        if settings.volc_avatar_image_path:
            path = settings.resolve_project_path(settings.volc_avatar_image_path)
            if not Path(path).is_file():
                raise ExternalServiceError(
                    f"数字人形象照片不存在：{path}（请检查 VOLC_AVATAR_IMAGE_PATH）"
                )
            suffix = Path(path).suffix.lower() or ".jpg"
            object_key = f"digital-human/{task_id}-{secrets.token_hex(8)}/portrait{suffix}"
            url = await storage_service.upload_public(Path(path), object_key)
            self._validate_public_audio_url(url)
            return url, object_key
        if settings.volc_avatar_image_url:
            return settings.volc_avatar_image_url, None
        return "", None

    @staticmethod
    def _preflight_avatar_audio(narration: Path) -> None:
        """提交前预检口播时长（1.5 路线实测上限 65 秒）：超限本地报错，省一次必败的远程排队。
        测不出时长不拦截（远端仍会校验），只做能力范围内的预防。"""
        from app.services.volc_visual import audio_max_seconds

        limit = audio_max_seconds()
        if not limit:
            return
        try:
            import wave

            with wave.open(str(narration), "rb") as wf:
                seconds = wf.getnframes() / (wf.getframerate() or 1)
        except Exception:
            return
        if seconds > limit:
            raise ExternalServiceError(
                f"口播音频约 {seconds:.0f} 秒，超过当前数字人模型上限 {limit} 秒："
                "请精简文案后重试，或把 VOLC_AVATAR_REQ_KEY 切回 2.0"
                "（realman_avatar_picture_omni20_cvtob，≤300 秒）"
            )

    async def _volc_avatar(
        self,
        plan: ScriptPlan,
        task_id: int,
        current: dict[str, Any],
        on_progress: ProgressCallback,
        on_state: StateCallback,
    ) -> tuple[str, dict[str, str] | None]:
        """火山数字人：文案 → TTS 整段口播 → 上传公网 URL → CVSubmitTask → CVGetResult。"""
        if not settings.volc_avatar_configured:
            raise IntegrationNotConfigured(
                "火山数字人尚未配置 VOLC_ACCESS_KEY / VOLC_SECRET_KEY"
            )
        work_dir = self._work_dir(task_id)
        task_id_remote = str(current.get("provider_task_id") or "")
        if not task_id_remote:
            narration = await self._build_avatar_audio(plan, work_dir)
            self._preflight_avatar_audio(narration)
            await on_progress(20)
            # 火山媒体拉取不吃签名 URL（对照实验确认）→ 对象级 public-read 直链，
            # 随机路径防枚举，任务结束由 processing 收尾删除 + OSS 生命周期兜底
            temp_keys: list[str] = []
            object_key = f"digital-human/{task_id}-{secrets.token_hex(8)}/narration.wav"
            audio_url = await storage_service.upload_public(narration, object_key)
            self._validate_public_audio_url(audio_url)
            temp_keys.append(object_key)
            image_kwargs: dict[str, Any] = {}
            from app.services.volc_visual import requires_image

            if requires_image():
                image_url, image_key = await self._stage_avatar_image(task_id)
                if image_url:
                    image_kwargs["image_url"] = image_url
                if image_key:
                    temp_keys.append(image_key)
            await on_state(
                {
                    "provider_state": "posting",
                    "dh_temp_object_keys": temp_keys,
                }
            )
            try:
                task_id_remote = await submit_avatar_task(audio_url, **image_kwargs)
            except VolcNetworkError as exc:
                await on_state({"provider_state": "create_outcome_unknown"})
                raise ExternalServiceError(
                    "火山数字人提交结果未知，为避免重复扣费不会自动重试"
                ) from exc
            except ExternalServiceError:
                await on_state({"provider_state": "create_rejected"})
                raise
            await on_state(
                {
                    "provider_state": "provider_task_saved",
                    "provider_task_id": task_id_remote,
                }
            )
        await on_progress(30)
        deadline = time.monotonic() + settings.ai_video_timeout
        read_failures = 0
        while time.monotonic() < deadline:
            try:
                result = await get_task_result(task_id_remote)
                read_failures = 0
            except VolcNetworkError as exc:
                read_failures += 1
                if read_failures >= 5:
                    raise ExternalServiceError("连续查询火山数字人任务失败") from exc
                await asyncio.sleep(min(settings.volc_avatar_poll_interval, 15))
                continue
            status = str(
                _find_value(result, {"status", "task_status", "state"}) or ""
            ).upper()
            if status in {"DONE", "SUCCEEDED", "SUCCESS", "COMPLETED"}:
                video_url = str(
                    _find_value(result, {"video_url", "_video_url", "url"}) or ""
                )
                if not video_url:
                    raise ExternalServiceError("火山数字人成功响应中没有视频地址")
                return video_url, None
            if status in {"FAILED", "ERROR", "EXPIRED", "CANCELED", "CANCELLED"}:
                message = _find_value(result, {"message", "error_message", "msg"})
                raise ExternalServiceError(f"火山数字人生成失败：{message or status}")
            if status not in {
                "",
                "PENDING",
                "QUEUED",
                "IN_QUEUE",
                "RUNNING",
                "PROCESSING",
                "GENERATING",
                "IN_PROGRESS",
                "WAITING",
            }:
                raise ExternalServiceError(f"火山数字人返回未知任务状态：{status}")
            await on_progress(45 if status in {"RUNNING", "PROCESSING", "IN_PROGRESS"} else 25)
            await asyncio.sleep(settings.volc_avatar_poll_interval)
        raise ExternalServiceError("火山数字人视频生成超时")

    async def generate(
        self,
        provider: str,
        task_id: int,
        plan: ScriptPlan,
        *,
        aspect_ratio: str,
        duration: int,
        current: dict[str, Any],
        on_progress: ProgressCallback,
        on_state: StateCallback,
    ) -> dict[str, str]:
        work_dir = self._work_dir(task_id)
        video_path = work_dir / "provider.mp4"
        if video_path.exists():
            video_path.unlink()
        prompt = _prompt(plan, duration, aspect_ratio)
        await on_progress(10)
        if provider == "gemini_omni":
            await self._gemini(
                prompt, aspect_ratio, current, video_path, on_state
            )
        elif provider == "seedance_2":
            url, headers = await self._seedance(
                prompt,
                aspect_ratio,
                duration,
                current,
                on_progress,
                on_state,
            )
            await self._download(url, video_path, headers=headers)
        elif provider == "happyhorse":
            url, headers = await self._happyhorse(
                prompt,
                aspect_ratio,
                duration,
                current,
                on_progress,
                on_state,
            )
            await self._download(url, video_path, headers=headers)
        elif provider == "volc_avatar":
            url, headers = await self._volc_avatar(
                plan,
                task_id,
                current,
                on_progress,
                on_state,
            )
            await self._download(url, video_path, headers=headers)
        else:
            raise IntegrationNotConfigured(f"未知 AI 视频模型：{provider}")
        await on_state({"provider_state": "video_downloaded"})
        await on_progress(82)
        return await video_service.publish_external(
            task_id, video_path, on_progress=on_progress
        )


ai_video_service = AIVideoService()
