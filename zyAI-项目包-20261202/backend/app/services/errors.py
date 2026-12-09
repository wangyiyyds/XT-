class IntegrationNotConfigured(RuntimeError):
    pass


class ExternalServiceError(RuntimeError):
    pass


class LexiangAPIError(ExternalServiceError):
    """腾讯乐享 OpenAPI 调用失败（鉴权、限频、权限或响应结构异常）。"""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code

