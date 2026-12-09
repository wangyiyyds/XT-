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
            # slash_safe=True：默认会把 key 里的 "/" 转义成 %2F，部分外部服务（如火山数字人）严格解析会 404
            return await asyncio.to_thread(
                bucket.sign_url, "GET", object_key, 7 * 24 * 3600, slash_safe=True
            )
        except IntegrationNotConfigured:
            raise
        except Exception as exc:
            raise ExternalServiceError("OSS 上传失败") from exc

    async def upload_public(self, source: Path, object_key: str) -> str:
        """对象级公共读上传（火山数字人等外部服务的媒体拉取用）。

        与 upload 的区别：返回无签名参数的公网直链，并把**该对象**（而非桶）
        ACL 设为 public-read。object_key 必须含随机段防枚举（如
        digital-human/{task_id}-{token}/...），调用方负责用完后 delete_object，
        并建议对 digital-human/ 前缀配置 OSS 生命周期自动删除兜底。
        本地模式仍返回 PUBLIC_BASE_URL 拼接地址（外部厂商无法拉取，由调用方校验拦截）。
        """
        if settings.storage_provider != "oss":
            return await self.upload(source, object_key)
        try:
            import oss2

            bucket = self._oss_bucket()
            await asyncio.to_thread(
                bucket.put_object_from_file,
                object_key,
                str(source),
                headers={"x-oss-object-acl": "public-read"},
            )
            endpoint = settings.oss_endpoint or f"https://{settings.oss_region}.aliyuncs.com"
            domain = endpoint.split("//")[-1].strip("/")
            return f"https://{settings.oss_bucket}.{domain}/{object_key}"
        except Exception as exc:
            raise ExternalServiceError("OSS 公共读上传失败") from exc

    async def delete_object(self, object_key: str) -> None:
        """删除临时对象（数字人素材用后即删，缩小公网暴露窗口）。"""
        if settings.storage_provider != "oss":
            path = self.local_root / Path(object_key)
            if path.is_file():
                path.unlink()
            return
        try:
            bucket = self._oss_bucket()
            await asyncio.to_thread(bucket.delete_object, object_key)
        except Exception as exc:
            raise ExternalServiceError("OSS 临时对象删除失败") from exc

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

