from __future__ import annotations

import asyncio
import json

from app.config import settings


class SmsServiceUnavailable(RuntimeError):
    pass


class SmsService:
    @staticmethod
    def _send_aliyun(phone: str, code: str) -> None:
        from alibabacloud_dysmsapi20170525 import models as sms_models
        from alibabacloud_dysmsapi20170525.client import Client as SmsClient
        from alibabacloud_tea_openapi import models as open_api_models
        from alibabacloud_tea_util import models as util_models

        config = open_api_models.Config(
            access_key_id=settings.sms_access_key,
            access_key_secret=settings.sms_secret_key,
            endpoint=settings.sms_endpoint,
        )
        request = sms_models.SendSmsRequest(
            phone_numbers=phone,
            sign_name=settings.sms_sign_name,
            template_code=settings.sms_template_code,
            template_param=json.dumps({"code": code}, ensure_ascii=False),
        )
        response = SmsClient(config).send_sms_with_options(request, util_models.RuntimeOptions())
        body = response.body
        if body is None or body.code != "OK":
            message = getattr(body, "message", "未知错误")
            raise SmsServiceUnavailable(f"阿里云短信发送失败：{message}")

    async def send_code(self, phone: str, code: str) -> None:
        if settings.sms_provider == "console":
            if settings.is_production:
                raise SmsServiceUnavailable("生产环境禁止使用 console 短信服务")
            return

        if settings.sms_provider == "disabled":
            raise SmsServiceUnavailable("短信服务尚未配置")

        if not all(
            [
                settings.sms_access_key,
                settings.sms_secret_key,
                settings.sms_sign_name,
                settings.sms_template_code,
            ]
        ):
            raise SmsServiceUnavailable("阿里云短信参数不完整")

        try:
            await asyncio.to_thread(self._send_aliyun, phone, code)
        except SmsServiceUnavailable:
            raise
        except Exception as exc:
            raise SmsServiceUnavailable("阿里云短信调用失败，请检查密钥、签名和模板") from exc


sms_service = SmsService()
