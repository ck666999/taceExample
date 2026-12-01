"""可观测性测试：trace 透传、调用计量、成本估算、网关埋点。"""

from decimal import Decimal

import pytest
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.platform import usage_service
from app.modules.platform.gateway import (
    CallRecord,
    MockProvider,
    ModelGateway,
    ProviderError,
)
from fastapi.testclient import TestClient

TENANT = 990201


def test_trace_id_is_generated_and_echoed():
    client = TestClient(app)

    first = client.get("/health")
    assert first.status_code == 200
    generated = first.headers.get("X-Trace-Id")
    assert generated

    second = client.get("/health", headers={"X-Trace-Id": "trace-fixed-001"})
    assert second.headers["X-Trace-Id"] == "trace-fixed-001"


def test_estimate_cost_uses_default_price():
    cost = usage_service.estimate_cost("unknown-model", 1000, 500)
    assert cost == Decimal("0.0050")


@pytest.fixture
async def session():
    async with SessionFactory() as db:
        await usage_service.purge_calls(db, TENANT)
        try:
            yield db
        finally:
            await usage_service.purge_calls(db, TENANT)


async def test_record_and_summarize_calls(session):
    await usage_service.record_call(
        session,
        tenant_id=TENANT,
        trace_id="t-1",
        scene="chat",
        record=CallRecord(
            task="chat",
            model="m1",
            ok=True,
            latency_ms=120,
            prompt_tokens=1000,
            completion_tokens=500,
        ),
    )
    await usage_service.record_call(
        session,
        tenant_id=TENANT,
        trace_id="t-2",
        scene="chat",
        record=CallRecord(
            task="chat", model="m1", ok=False, latency_ms=0, prompt_tokens=0, completion_tokens=0
        ),
        error_code="50301",
    )

    summary = await usage_service.summarize_calls(session, TENANT)
    assert summary["calls"] == 2
    assert summary["tokens_in"] == 1000
    assert summary["tokens_out"] == 500
    assert summary["cost_cny"] == pytest.approx(0.005)
    assert summary["success_rate"] == 0.5

    other = await usage_service.summarize_calls(session, 990202)
    assert other["calls"] == 0


async def test_gateway_emits_records_to_recorder():
    emitted: list[CallRecord] = []

    async def recorder(record: CallRecord) -> None:
        emitted.append(record)

    gateway = ModelGateway(
        providers={"mock": MockProvider()},
        default_models=("mock",),
        recorder=recorder,
    )
    await gateway.chat("chat", [{"role": "user", "content": "你好"}])
    assert emitted[-1].ok is True
    assert emitted[-1].model == "mock"


async def test_gateway_emits_failed_record():
    emitted: list[CallRecord] = []

    async def recorder(record: CallRecord) -> None:
        emitted.append(record)

    class Broken:
        async def chat(self, request):
            raise ProviderError("down")

    gateway = ModelGateway(
        providers={"broken": Broken()}, default_models=("broken",), recorder=recorder
    )
    with pytest.raises(Exception):  # noqa: B017 - 测试中捕获所有异常
        await gateway.chat("chat", [{"role": "user", "content": "hi"}])
    assert emitted[-1].ok is False


async def test_recorder_failure_does_not_break_chat():
    async def recorder(record: CallRecord) -> None:
        raise RuntimeError("metrics down")

    gateway = ModelGateway(
        providers={"mock": MockProvider()}, default_models=("mock",), recorder=recorder
    )
    resp = await gateway.chat("chat", [{"role": "user", "content": "hi"}])
    assert resp.text == "mock:hi"
