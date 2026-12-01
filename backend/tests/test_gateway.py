"""AI 网关测试：路由、降级、重试、计量与错误收敛。"""

import httpx
import pytest
from app.core.errors import AppError, ErrorCode
from app.modules.platform.gateway import (
    ChatRequest,
    HTTPProvider,
    MockProvider,
    ModelGateway,
    ProviderError,
    Route,
)


class FailingProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def chat(self, request: ChatRequest):
        self.calls += 1
        raise ProviderError("boom")


async def test_mock_provider_echoes_last_user_message():
    gateway = ModelGateway(providers={"mock": MockProvider()}, default_models=("mock",))
    resp = await gateway.chat("chat", [{"role": "user", "content": "什么是余角"}])
    assert resp.text == "mock:什么是余角"
    assert resp.prompt_tokens > 0
    assert gateway.records[-1].ok is True


async def test_gateway_falls_back_to_next_model():
    failing = FailingProvider()
    gateway = ModelGateway(
        providers={"primary": failing, "backup": MockProvider()},
        routes={"chat": Route(models=("primary", "backup"))},
        default_models=("primary",),
    )
    resp = await gateway.chat("chat", [{"role": "user", "content": "hello"}])
    assert resp.text == "mock:hello"
    assert failing.calls == 1
    assert gateway.records[-1].attempts == 2


async def test_gateway_raises_upstream_when_all_models_fail():
    gateway = ModelGateway(
        providers={"only": FailingProvider()},
        default_models=("only",),
    )
    with pytest.raises(AppError) as exc:
        await gateway.chat("chat", [{"role": "user", "content": "hi"}])
    assert exc.value.code == ErrorCode.UPSTREAM
    assert gateway.records[-1].ok is False


async def test_gateway_uses_route_specific_model():
    seen: list[str] = []

    class RecordingProvider:
        async def chat(self, request: ChatRequest):
            seen.append(request.model)
            from app.modules.platform.gateway import ChatResponse

            return ChatResponse(text="ok", model=request.model)

    gateway = ModelGateway(
        providers={"grader-v1": RecordingProvider()},
        routes={"grade": Route(models=("grader-v1",))},
        default_models=("mock",),
    )
    await gateway.chat("grade", [{"role": "user", "content": "判分"}])
    assert seen == ["grader-v1"]


async def test_http_provider_retries_then_succeeds():
    responses = [
        httpx.Response(500, json={"error": "busy"}),
        httpx.Response(
            200,
            json={
                "model": "m1",
                "choices": [{"message": {"content": "重试成功"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    provider = HTTPProvider(
        base_url="http://model.local",
        api_key="k",
        max_retries=1,
        backoff_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    resp = await provider.chat(
        ChatRequest(messages=[{"role": "user", "content": "hi"}], model="m1")
    )
    assert resp.text == "重试成功"
    assert resp.prompt_tokens == 11
    assert resp.completion_tokens == 7


async def test_http_provider_exhausts_retries():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    provider = HTTPProvider(
        base_url="http://model.local",
        max_retries=1,
        backoff_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderError):
        await provider.chat(ChatRequest(messages=[{"role": "user", "content": "hi"}], model="m1"))
