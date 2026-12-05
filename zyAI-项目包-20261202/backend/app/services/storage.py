from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


class StorageService:
    @property
    def local_root(self) -> Path:
        root = settings.resolve_project_path(settings.local_media_root)
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _oss_bucket(self):
        import oss2

        if not all(
            (
                settings.oss_access_key,
                settings.oss_secret_key,
                settings.oss_bucket,
                settings.oss_region,
            )
        ):
            raise IntegrationNotConfigured("阿里云 OSS 参数不完整")
        endpoint = settings.oss_endpoint or f"https://{settings.oss_region}.aliyuncs.com"
        auth = oss2.Auth(settings.oss_access_key, settings.oss_secret_key)
        return oss2.Bucket(auth, endpoint, settings.oss_bucket)

    async def upload(self, source: Path, object_key: str) -> str:
        if settings.storage_provider == "local":
            destination = self.local_root / Path(object_key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.copy2, source, destination)
            return f"{settings.public_base_url.rstrip('/')}/media/{object_key}"

        if settings.storage_provider != "oss":
            raise IntegrationNotConfigured("对象存储尚未启用")

        try:
            bucket = self._oss_bucket()
            await asyncio.to_thread(bucket.put_object_from_file, object_key, str(source))
            if settings.oss_public_base_url:
                return f"{settings.oss_public_base_url.rstrip('/')}/{object_key}"
            return await asyncio.to_thread(bucket.sign_url, "GET", object_key, 7 * 24 * 3600)
        except IntegrationNotConfigured:
            raise
        except Exception as exc:
            raise ExternalServiceError("OSS 上传失败") from exc

    async def download(self, object_key: str, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if settings.storage_provider == "local":
            source = self.local_root / Path(object_key)
            if not source.is_file():
                raise ExternalServiceError("本地媒体文件不存在")
            await asyncio.to_thread(shutil.copy2, source, destination)
            return
        try:
            bucket = self._oss_bucket()
            await asyncio.to_thread(bucket.get_object_to_file, object_key, str(destination))
        except IntegrationNotConfigured:
            raise
        except Exception as exc:
            raise ExternalServiceError("OSS 下载失败") from exc


storage_service = StorageService()

