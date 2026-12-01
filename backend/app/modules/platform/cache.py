"""两级缓存：精确命中 + 语义近似命中。

- 精确层：规范化问题做 SHA-256，直接取 JSON。
- 语义层：问题向量余弦相似度 ≥ 阈值时命中；向量由 Embedder 产出。
- 版本隔离：缓存键包含教材版本；`invalidate_version` 可按命名空间+版本清理。
- 质量门控：置信度低于阈值的回答不写缓存，避免错误答案被放大。

当前 Embedder 为离线哈希实现，A7 接入真实向量模型后替换，不影响缓存结构。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Protocol

from app.core.config import settings
from redis.asyncio import Redis

_SEMANTIC_MAX_ENTRIES = 200
_NORMALIZE_PATTERN = re.compile(r"[^\u4e00-\u9fffa-z0-9]+")


@dataclass(frozen=True)
class CacheEntry:
    answer: str
    confidence: float
    citations: list[dict] = field(default_factory=list)
    created_at: str = ""


@dataclass(frozen=True)
class CacheHit:
    entry: CacheEntry
    hit_type: str  # exact / semantic


class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...


def normalize_query(text: str) -> str:
    return _NORMALIZE_PATTERN.sub("", text.lower())


class HashingEmbedder:
    """字符双字哈希向量，离线可用；仅用于开发与降级。"""

    def __init__(self, dim: int = 256) -> None:
        self._dim = dim

    def embed(self, text: str) -> list[float]:
        normalized = normalize_query(text)
        grams = [normalized[i : i + 2] for i in range(max(0, len(normalized) - 1))] or [normalized]
        vector = [0.0] * self._dim
        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self._dim
            vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
        norm = math.sqrt(sum(value * value for value in vector))
        return [value / norm for value in vector] if norm else vector


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class ResponseCache:
    def __init__(
        self,
        redis: Redis,
        *,
        embedder: Embedder | None = None,
        ttl_seconds: int = 3600,
        similarity_threshold: float = 0.9,
        min_confidence: float = 0.7,
    ) -> None:
        self._redis = redis
        self._embedder = embedder
        self._ttl = ttl_seconds
        self._threshold = similarity_threshold
        self._min_confidence = min_confidence

    @staticmethod
    def _exact_key(namespace: str, tenant_id: int, version: str, query: str) -> str:
        fingerprint = hashlib.sha256(normalize_query(query).encode("utf-8")).hexdigest()
        return f"cache:exact:{namespace}:{tenant_id}:{version}:{fingerprint}"

    @staticmethod
    def _semantic_key(namespace: str, tenant_id: int, version: str) -> str:
        return f"cache:sem:{namespace}:{tenant_id}:{version}"

    @staticmethod
    def _tag_key(namespace: str, tenant_id: int, version: str) -> str:
        return f"cache:tag:{namespace}:{version}:{tenant_id}"

    async def get(
        self, namespace: str, tenant_id: int, version: str, query: str
    ) -> CacheHit | None:
        exact_key = self._exact_key(namespace, tenant_id, version, query)
        raw = await self._redis.get(exact_key)
        if raw:
            return CacheHit(entry=CacheEntry(**json.loads(raw)), hit_type="exact")

        if self._embedder is None:
            return None

        index_key = self._semantic_key(namespace, tenant_id, version)
        candidates = await self._redis.hgetall(index_key)
        if not candidates:
            return None

        query_vector = self._embedder.embed(query)
        best_score = 0.0
        best_entry: CacheEntry | None = None
        for payload in candidates.values():
            item = json.loads(payload)
            score = _cosine(query_vector, item["vector"])
            if score > best_score:
                best_score = score
                best_entry = CacheEntry(**item["entry"])

        if best_entry is not None and best_score >= self._threshold:
            return CacheHit(entry=best_entry, hit_type="semantic")
        return None

    async def set(
        self, namespace: str, tenant_id: int, version: str, query: str, entry: CacheEntry
    ) -> bool:
        """置信度不足时不写缓存，返回 False。"""
        if entry.confidence < self._min_confidence:
            return False

        body = json.dumps(asdict(entry), ensure_ascii=False)
        exact_key = self._exact_key(namespace, tenant_id, version, query)
        tag_key = self._tag_key(namespace, tenant_id, version)
        await self._redis.set(exact_key, body, ex=self._ttl)
        await self._redis.sadd(tag_key, exact_key)
        await self._redis.expire(tag_key, self._ttl)

        if self._embedder is not None:
            index_key = self._semantic_key(namespace, tenant_id, version)
            field_key = hashlib.sha256(normalize_query(query).encode("utf-8")).hexdigest()
            await self._redis.hset(
                index_key,
                field_key,
                json.dumps(
                    {"vector": self._embedder.embed(query), "entry": asdict(entry)},
                    ensure_ascii=False,
                ),
            )
            await self._redis.expire(index_key, self._ttl)
            await self._prune(index_key)
        return True

    async def _prune(self, index_key: str) -> None:
        if await self._redis.hlen(index_key) <= _SEMANTIC_MAX_ENTRIES:
            return
        items = await self._redis.hgetall(index_key)
        ordered = sorted(
            items.items(),
            key=lambda pair: json.loads(pair[1]).get("entry", {}).get("created_at", ""),
        )
        overflow = len(ordered) - _SEMANTIC_MAX_ENTRIES
        stale = [field for field, _ in ordered[:overflow]]
        if stale:
            await self._redis.hdel(index_key, *stale)

    async def invalidate_version(self, namespace: str, version: str) -> int:
        """按命名空间 + 版本清理，返回清理的键数量。"""
        removed = 0
        async for tag_key in self._redis.scan_iter(match=f"cache:tag:{namespace}:{version}:*"):
            members = await self._redis.smembers(tag_key)
            if members:
                await self._redis.delete(*members)
                removed += len(members)
            await self._redis.delete(tag_key)

        async for index_key in self._redis.scan_iter(match=f"cache:sem:{namespace}:*:{version}"):
            await self._redis.delete(index_key)
            removed += 1
        return removed


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


@lru_cache
def get_cache() -> ResponseCache:
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    return ResponseCache(
        client,
        embedder=HashingEmbedder(),
        ttl_seconds=settings.cache_ttl_seconds,
        similarity_threshold=settings.cache_similarity_threshold,
        min_confidence=settings.cache_min_confidence,
    )
