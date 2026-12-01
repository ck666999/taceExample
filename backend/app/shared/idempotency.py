"""写接口幂等：Redis 预留 + 响应回放。

同一 ``(scope, tenant_id, key)`` 首次请求以 ``SET NX`` 预留，处理完成后回写响应；
重复请求指纹一致则回放首次结果，指纹不一致视为幂等键冲突。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from redis.asyncio import Redis

KEY_TTL_SECONDS = 24 * 3600
_RUNNING = "RUNNING"
_DONE = "DONE"


def fingerprint(payload: Any) -> str:
    """请求体指纹：字段顺序无关，枚举/日期按 JSON 规则序列化。"""
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class IdempotencyGuard:
    def __init__(self, redis: Redis, ttl_seconds: int = KEY_TTL_SECONDS) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    @staticmethod
    def _key(scope: str, tenant_id: int, key: str) -> str:
        return f"idem:{scope}:{tenant_id}:{key}"

    async def reserve(
        self, scope: str, tenant_id: int, key: str, payload_fingerprint: str
    ) -> dict[str, Any] | None:
        """返回已完成响应表示回放；返回 None 表示已预留，可以继续执行。"""
        redis_key = self._key(scope, tenant_id, key)
        record = {"fingerprint": payload_fingerprint, "state": _RUNNING, "response": None}
        created = await self._redis.set(redis_key, json.dumps(record), nx=True, ex=self._ttl)
        if created:
            return None

        raw = await self._redis.get(redis_key)
        if raw is None:
            # 预留键恰好在两次命令之间过期，重新抢占一次
            created = await self._redis.set(redis_key, json.dumps(record), nx=True, ex=self._ttl)
            if created:
                return None
            raw = await self._redis.get(redis_key)

        stored = json.loads(raw)
        if stored["fingerprint"] != payload_fingerprint:
            raise AppError(ErrorCode.CONFLICT, "幂等键已被其他请求使用")
        if stored["state"] == _DONE:
            return stored["response"]
        raise AppError(ErrorCode.CONFLICT, "相同幂等键的请求正在处理中")

    async def save(
        self,
        scope: str,
        tenant_id: int,
        key: str,
        payload_fingerprint: str,
        response: Any,
    ) -> None:
        record = {"fingerprint": payload_fingerprint, "state": _DONE, "response": response}
        await self._redis.set(self._key(scope, tenant_id, key), json.dumps(record), ex=self._ttl)

    async def release(self, scope: str, tenant_id: int, key: str) -> None:
        await self._redis.delete(self._key(scope, tenant_id, key))


_guards: dict[int, IdempotencyGuard] = {}


def get_idempotency_guard() -> IdempotencyGuard:
    """按事件循环缓存客户端：Redis 连接与事件循环绑定，跨循环复用会失效。"""
    loop = asyncio.get_running_loop()
    guard = _guards.get(id(loop))
    if guard is None:
        guard = IdempotencyGuard(Redis.from_url(settings.redis_url, decode_responses=True))
        _guards[id(loop)] = guard
    return guard
