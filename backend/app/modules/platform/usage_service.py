"""模型调用计量：落库、成本估算、按租户汇总。

单价为占位值，A7 模型采购确定后替换；未配置的模型统一走 default 档。
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import structlog
from app.modules.platform.gateway import CallRecord
from app.modules.platform.models import AiCallLog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

# 单位：元 / 千 token（输入，输出）
PRICE_PER_1K_TOKENS: dict[str, tuple[Decimal, Decimal]] = {
    "default": (Decimal("0.002"), Decimal("0.006")),
}


def estimate_cost(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    price_in, price_out = PRICE_PER_1K_TOKENS.get(model, PRICE_PER_1K_TOKENS["default"])
    cost = (Decimal(tokens_in) * price_in + Decimal(tokens_out) * price_out) / Decimal(1000)
    return cost.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


async def record_call(
    session: AsyncSession,
    *,
    tenant_id: int,
    trace_id: str,
    scene: str,
    record: CallRecord,
    error_code: str | None = None,
) -> AiCallLog:
    log = AiCallLog(
        tenant_id=tenant_id,
        trace_id=(trace_id or "-")[:64],
        scene=(scene or record.task)[:32],
        model=(record.model or "unknown")[:64],
        tokens_in=record.prompt_tokens,
        tokens_out=record.completion_tokens,
        latency_ms=record.latency_ms,
        cost_cny=estimate_cost(record.model, record.prompt_tokens, record.completion_tokens),
        status="SUCCESS" if record.ok else "FAILED",
        error_code=error_code,
    )
    session.add(log)
    await session.commit()
    await session.refresh(log)

    logger.info(
        "model_call",
        trace_id=log.trace_id,
        tenant_id=tenant_id,
        scene=log.scene,
        model=log.model,
        tokens_in=log.tokens_in,
        tokens_out=log.tokens_out,
        latency_ms=log.latency_ms,
        cost_cny=str(log.cost_cny),
        status=log.status,
        error_code=error_code,
    )
    return log


def make_recorder(
    session: AsyncSession,
    *,
    tenant_id: int,
    trace_id: str,
    scene: str,
    error_code: str | None = None,
):
    """生成绑定租户与 trace 的网关回调。"""

    async def _record(record: CallRecord) -> None:
        await record_call(
            session,
            tenant_id=tenant_id,
            trace_id=trace_id,
            scene=scene,
            record=record,
            error_code=error_code,
        )

    return _record


async def summarize_calls(session: AsyncSession, tenant_id: int) -> dict[str, object]:
    base = select(
        func.count(AiCallLog.id),
        func.coalesce(func.sum(AiCallLog.tokens_in), 0),
        func.coalesce(func.sum(AiCallLog.tokens_out), 0),
        func.coalesce(func.sum(AiCallLog.cost_cny), 0),
        func.coalesce(func.sum(func.if_(AiCallLog.status == "SUCCESS", 1, 0)), 0),
    ).where(AiCallLog.tenant_id == tenant_id)

    calls, tokens_in, tokens_out, cost, success = (await session.execute(base)).one()
    calls = int(calls)
    return {
        "calls": calls,
        "tokens_in": int(tokens_in),
        "tokens_out": int(tokens_out),
        "cost_cny": float(cost),
        "success_rate": round(int(success) / calls, 4) if calls else 0.0,
    }


async def purge_calls(session: AsyncSession, tenant_id: int) -> None:
    from sqlalchemy import delete

    await session.execute(delete(AiCallLog).where(AiCallLog.tenant_id == tenant_id))
    await session.commit()
