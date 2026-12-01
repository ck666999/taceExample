"""AI 网关：统一模型出口，负责路由、重试、降级与计量。

设计约束：
- 业务代码不得直连模型 SDK，只能通过本网关；
- 所有失败在网关内收敛，对上层只抛 UPSTREAM 错误；
- Provider 可替换（Mock / HTTP），便于 A7 未定期间联调。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from app.core.errors import AppError, ErrorCode


@dataclass(frozen=True)
class ChatRequest:
    messages: list[dict[str, str]]
    model: str = ""
    temperature: float = 0.2
    max_tokens: int = 1024
    timeout: float = 30.0


@dataclass(frozen=True)
class ChatResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0


class ProviderError(Exception):
    """Provider 内部可重试错误。"""


class Provider(Protocol):
    async def chat(self, request: ChatRequest) -> ChatResponse: ...


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockProvider:
    """离线联调用：固定回显最后一条用户消息，便于断言。"""

    async def chat(self, request: ChatRequest) -> ChatResponse:
        started = time.perf_counter()
        last_user = next(
            (m["content"] for m in reversed(request.messages) if m.get("role") == "user"),
            "",
        )
        if "FAIL" in last_user:
            raise ProviderError("mock failure triggered")
        text = f"mock:{last_user}"
        return ChatResponse(
            text=text,
            model=request.model or "mock",
            prompt_tokens=_estimate_tokens("".join(m.get("content", "") for m in request.messages)),
            completion_tokens=_estimate_tokens(text),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class HTTPProvider:
    """OpenAI 兼容协议的 HTTP Provider，内置指数退避重试。"""

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        max_retries: int = 2,
        backoff_seconds: float = 0.2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._transport = transport

    async def chat(self, request: ChatRequest) -> ChatResponse:
        started = time.perf_counter()
        payload = {
            "model": request.model,
            "messages": request.messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

        async with httpx.AsyncClient(timeout=request.timeout, transport=self._transport) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    resp = await client.post(
                        f"{self._base_url}/chat/completions", json=payload, headers=headers
                    )
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise ProviderError(f"upstream status {resp.status_code}")
                    resp.raise_for_status()
                    body = resp.json()
                    text = body["choices"][0]["message"]["content"]
                    usage = body.get("usage") or {}
                    return ChatResponse(
                        text=text,
                        model=body.get("model", request.model),
                        prompt_tokens=int(usage.get("prompt_tokens", 0)),
                        completion_tokens=int(usage.get("completion_tokens", 0)),
                        latency_ms=int((time.perf_counter() - started) * 1000),
                    )
                except (httpx.HTTPError, ProviderError, KeyError, IndexError, ValueError):
                    if attempt >= self._max_retries:
                        raise
                    await asyncio.sleep(self._backoff * (2**attempt))

        raise ProviderError("unreachable")


@dataclass(frozen=True)
class Route:
    """按任务类型配置模型顺序，前者失败时自动降级到后者。"""

    models: tuple[str, ...]


@dataclass
class CallRecord:
    task: str
    model: str
    ok: bool
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    attempts: int = 1


@dataclass
class ModelGateway:
    """路由 + 降级 + 调用记录。

    providers 以模型名为键；routes 以任务类型为键（chat / grade / question / summary）。
    """

    providers: dict[str, Provider]
    routes: dict[str, Route] = field(default_factory=dict)
    default_models: tuple[str, ...] = ("mock",)
    records: list[CallRecord] = field(default_factory=list)
    recorder: Callable[[CallRecord], Awaitable[None]] | None = None

    async def _emit(self, record: CallRecord) -> None:
        """计量回调失败不影响主链路。"""
        if self.recorder is None:
            return
        try:
            await self.recorder(record)
        except Exception:  # noqa: BLE001 - 观测埋点不得影响业务
            return

    def _models_for(self, task: str) -> tuple[str, ...]:
        route = self.routes.get(task)
        return route.models if route and route.models else self.default_models

    async def chat(self, task: str, messages: list[dict[str, str]], **kwargs) -> ChatResponse:
        tenant_id: int | None = kwargs.pop("tenant_id", None)
        # 租户配额前置检查（二期新增）
        if tenant_id is not None:
            from app.modules.platform.quota import QuotaExceededError, QuotaService

            try:
                # 粗估：每条消息 ~250 chars → ~125 tokens；加 completion buffer 2048
                estimated = sum(len(m.get("content", "")) for m in messages) // 2 + 2048
                await QuotaService().check_and_consume(tenant_id, estimated)
            except QuotaExceededError:
                # R7 可观测性：记录配额耗尽事件
                try:
                    from app.modules.platform.metrics import record_quota_exceeded

                    record_quota_exceeded(tenant_id=tenant_id)
                except Exception:  # noqa: S110
                    pass
                raise  # 配额耗尽时 429 透传
            except Exception:  # noqa: S110 - Redis 不可用等，降级不检查
                pass

        models = self._models_for(task)
        last_error: Exception | None = None

        for index, model in enumerate(models):
            provider = self.providers.get(model)
            if provider is None:
                last_error = ProviderError(f"provider not configured: {model}")
                continue
            request = ChatRequest(messages=messages, model=model, **kwargs)
            try:
                response = await provider.chat(request)
                # 实际消耗精算（回补差额）
                if tenant_id is not None:
                    try:
                        await QuotaService().check_and_consume(
                            tenant_id,
                            response.prompt_tokens + response.completion_tokens - estimated,
                        )
                    except QuotaExceededError:
                        pass  # 粗估已超，实际差额不再阻断
                    except Exception:  # noqa: S110 - Redis 异常静默
                        pass
                record = CallRecord(
                    task=task,
                    model=response.model,
                    ok=True,
                    latency_ms=response.latency_ms,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    attempts=index + 1,
                )
                self.records.append(record)
                await self._emit(record)
                # R7 AI 可观测性：Prometheus 指标采集
                try:
                    from app.modules.platform.metrics import record_call

                    record_call(
                        task=task,
                        model=response.model,
                        tenant_id=tenant_id or 0,
                        tokens_in=response.prompt_tokens,
                        tokens_out=response.completion_tokens,
                        latency_s=response.latency_ms / 1000.0,
                        ok=True,
                    )
                except Exception:  # noqa: S110
                    pass
                return response
            except Exception as exc:  # noqa: BLE001 - 网关需收敛所有上游异常
                last_error = exc
                continue

        failed = CallRecord(
            task=task,
            model=",".join(models),
            ok=False,
            latency_ms=0,
            prompt_tokens=0,
            completion_tokens=0,
            attempts=len(models),
        )
        self.records.append(failed)
        await self._emit(failed)
        raise AppError(ErrorCode.UPSTREAM, "模型服务暂不可用，请稍后重试") from last_error
