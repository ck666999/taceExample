"""AI 网关租户 token 配额服务。

用法：
    from app.modules.platform.quota import QuotaService
    ok = await QuotaService().check_and_consume(tenant_id=1, estimated_tokens=500)

Redis 键设计：
    quota:{tenant_id}:daily_tokens       — 当日累计用量（带 TTL=到次日 00:00）
    quota:{tenant_id}:limit               — 租户配额值（缓存）

限流策略：
    - 按自然日重置；
    - 超阈值时抛 QuotaExceededError，HTTP 429；
    - 配额可通过 Tenant.ai_token_daily_limit 配置，默认 200_000 tokens；
    - 关闭：.env 设 EJQW_QUOTA_ENABLED=false。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from redis.asyncio import Redis


async def _redis() -> Redis:
    """懒加载 Redis 连接，复用底层连接池。"""
    if not hasattr(_redis, "_client") or _redis._client is None:
        _redis._client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis._client


class QuotaExceededError(AppError):
    """租户 AI token 配额耗尽（HTTP 429）。"""

    def __init__(self, tenant_id: int, used: int, limit: int) -> None:
        super().__init__(
            ErrorCode.RATE_LIMITED,
            f"租户 {tenant_id} 今日 AI token 配额已用完（{used}/{limit}）",
        )
        self.tenant_id = tenant_id
        self.used = used
        self.limit = limit


def _daily_reset_key(tenant_id: int) -> str:
    return f"quota:{tenant_id}:reset"


def _daily_used_key(tenant_id: int) -> str:
    return f"quota:{tenant_id}:daily_tokens"


def _seconds_until_midnight() -> int:
    """返回当前时刻到次日 UTC 00:00 的秒数，用作 TTL。"""
    now = datetime.now(UTC)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds())


class QuotaService:
    """租户 token 配额管理。"""

    DEFAULT_DAILY_LIMIT = 200_000  # 一期默认；可由租户 setting 覆盖

    async def _get_limit(self, tenant_id: int) -> int:
        """优先查 DB，回退默认值。此处为了避免每请求查 DB，走 Redis 缓存 1 分钟。"""
        redis = await _redis()
        cache_key = f"quota:{tenant_id}:limit_cache"
        cached = await redis.get(cache_key)
        if cached is not None:
            try:
                return int(cached)
            except ValueError:
                pass
        # 异步 import 避免循环依赖
        from app.infrastructure.db.session import SessionFactory
        from app.modules.identity.models import SysTenant
        from sqlalchemy import select

        limit = self.DEFAULT_DAILY_LIMIT
        try:
            async with SessionFactory() as session:
                stmt = select(SysTenant).where(SysTenant.id == tenant_id)
                row = (await session.execute(stmt)).scalar_one_or_none()
                if row and getattr(row, "ai_token_daily_limit", None):
                    limit = row.ai_token_daily_limit
        except Exception:  # noqa: S110 - DB 不可用时降级为默认配额
            pass
        await redis.set(cache_key, limit, ex=60)
        return limit

    async def check_and_consume(self, tenant_id: int, estimated_tokens: int) -> None:
        """检查并消耗配额。超阈值抛 QuotaExceededError。"""
        if not getattr(settings, "quota_enabled", True):
            return

        redis = await _redis()
        used_key = _daily_used_key(tenant_id)
        limit = await self._get_limit(tenant_id)
        # 确保 TTL：首次写入时设置到次日 00:00
        ttl = _seconds_until_midnight()
        await redis.expire(used_key, ttl)

        current = int(await redis.get(used_key) or 0)
        projected = current + estimated_tokens
        if projected > limit:
            raise QuotaExceededError(tenant_id, current, limit)

        # 原子 INCR + 重设 TTL
        await redis.incrby(used_key, estimated_tokens)
        await redis.expire(used_key, ttl)

    async def peek(self, tenant_id: int) -> dict[str, int]:
        """查看当前租户配额用量。"""
        redis = await _redis()
        used = int(await redis.get(_daily_used_key(tenant_id)) or 0)
        limit = await self._get_limit(tenant_id)
        return {"used": used, "limit": limit, "remaining": max(0, limit - used)}
