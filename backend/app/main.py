"""应用入口：只做装配，不写业务逻辑。"""

import os
import time
from uuid import uuid4

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response as PlainResponse


def _build_metrics_registry() -> CollectorRegistry:
    """多 worker 部署时用多进程注册表汇总各进程指标，单进程直接用默认注册表。"""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        return registry
    return REGISTRY


METRICS_REGISTRY = _build_metrics_registry()

REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total number of requests by method, status and handler.",
    ["method", "status", "handler"],
)
REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Request latency by method and handler.",
    ["method", "handler"],
)


class TraceMiddleware(BaseHTTPMiddleware):
    """为每个请求生成/透传 trace_id，并写入响应头，便于按会话排查。"""

    async def dispatch(self, request: Request, call_next):
        trace_id = request.headers.get("X-Trace-Id") or uuid4().hex
        request.state.trace_id = trace_id
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response


class MetricsMiddleware(BaseHTTPMiddleware):
    """按路由模板统计请求数与耗时，供 Prometheus 抓取。"""

    async def dispatch(self, request: Request, call_next):
        if request.url.path in {"/metrics", "/health"}:
            return await call_next(request)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            handler = getattr(route, "path", None) or "unmatched"
            REQUESTS_TOTAL.labels(request.method, str(status_code), handler).inc()
            REQUEST_DURATION.labels(request.method, handler).observe(time.perf_counter() - started)


def create_app() -> FastAPI:
    if settings.app_env != "test":
        configure_logging()

    app = FastAPI(
        title="E 教千问 API",
        version="1.0.0",
        description="题目 / 考试 / 智教小E 一期接口契约",
        openapi_url="/openapi.json",
        docs_url="/docs" if settings.app_env != "prod" else None,
        redoc_url=None,
    )

    app.add_middleware(TraceMiddleware)
    app.add_middleware(MetricsMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-Id"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> PlainResponse:
        return PlainResponse(generate_latest(METRICS_REGISTRY), media_type=CONTENT_TYPE_LATEST)

    @app.get("/health", tags=["platform"], summary="健康检查")
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
