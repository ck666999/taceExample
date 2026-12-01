"""统一错误码与异常处理：所有响应必须是 {code, message, data, trace_id}。"""

from enum import IntEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ErrorCode(IntEnum):
    OK = 0
    BAD_REQUEST = 40001
    UNAUTHORIZED = 40101
    FORBIDDEN = 40301
    NOT_FOUND = 40401
    CONFLICT = 40901
    CONTENT_BLOCKED = 42201
    RATE_LIMITED = 42901
    INTERNAL = 50001
    SCHEMA_INVALID = 50002
    UPSTREAM = 50301


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.OK: 200,
    ErrorCode.BAD_REQUEST: 400,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.CONTENT_BLOCKED: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL: 500,
    ErrorCode.SCHEMA_INVALID: 502,
    ErrorCode.UPSTREAM: 503,
}


class AppError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        http_status: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status or HTTP_STATUS.get(code, 400)
        self.details = details


def envelope(
    data: Any = None,
    *,
    code: int = 0,
    message: str = "ok",
    trace_id: str = "-",
) -> dict[str, Any]:
    return {"code": int(code), "message": message, "data": data, "trace_id": trace_id}


def _trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "-")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=envelope(
                exc.details,
                code=exc.code,
                message=exc.message,
                trace_id=_trace_id(request),
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=envelope(
                {"errors": exc.errors()},
                code=ErrorCode.BAD_REQUEST,
                message="参数校验失败",
                trace_id=_trace_id(request),
            ),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=envelope(
                None,
                code=ErrorCode.INTERNAL,
                message="服务内部错误",
                trace_id=_trace_id(request),
            ),
        )
