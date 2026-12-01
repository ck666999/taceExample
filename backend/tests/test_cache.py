"""两级缓存测试：精确、语义、门控、隔离与失效。"""

import pytest
from app.core.config import settings
from app.modules.platform.cache import CacheEntry, HashingEmbedder, ResponseCache, now_iso
from redis.asyncio import Redis


class StubEmbedder:
    """把固定问题映射到二维向量，便于稳定验证语义层逻辑。"""

    MAPPING = {
        "什么是余角": [1.0, 0.0],
        "余角是什么": [0.995, 0.1],
        "今天天气如何": [0.0, 1.0],
    }

    def embed(self, text: str) -> list[float]:
        return self.MAPPING.get(text, [0.0, 0.0])


def _entry(answer: str, confidence: float = 0.9) -> CacheEntry:
    return CacheEntry(
        answer=answer, confidence=confidence, citations=[{"chapter": "4.3"}], created_at=now_iso()
    )


@pytest.fixture
async def cache():
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    await client.flushdb()
    try:
        yield ResponseCache(
            client,
            embedder=StubEmbedder(),
            ttl_seconds=60,
            similarity_threshold=0.95,
            min_confidence=0.7,
        )
    finally:
        await client.flushdb()
        await client.aclose()


async def test_exact_hit(cache):
    assert await cache.set("xoe", 1, "v1", "什么是余角？", _entry("和为90度")) is True
    hit = await cache.get("xoe", 1, "v1", "什么 是 余角")
    assert hit is not None
    assert hit.hit_type == "exact"
    assert hit.entry.answer == "和为90度"


async def test_semantic_hit(cache):
    await cache.set("xoe", 1, "v1", "什么是余角", _entry("和为90度"))
    hit = await cache.get("xoe", 1, "v1", "余角是什么")
    assert hit is not None
    assert hit.hit_type == "semantic"
    assert hit.entry.answer == "和为90度"


async def test_unrelated_question_misses(cache):
    await cache.set("xoe", 1, "v1", "什么是余角", _entry("和为90度"))
    assert await cache.get("xoe", 1, "v1", "今天天气如何") is None


async def test_low_confidence_is_not_cached(cache):
    assert await cache.set("xoe", 1, "v1", "什么是余角", _entry("不确定", confidence=0.4)) is False
    assert await cache.get("xoe", 1, "v1", "什么是余角") is None


async def test_cache_is_isolated_by_tenant_and_version(cache):
    await cache.set("xoe", 1, "v1", "什么是余角", _entry("和为90度"))
    assert await cache.get("xoe", 2, "v1", "什么是余角") is None
    assert await cache.get("xoe", 1, "v2", "什么是余角") is None


async def test_invalidate_version_clears_both_levels(cache):
    await cache.set("xoe", 1, "v1", "什么是余角", _entry("和为90度"))
    await cache.set("xoe", 1, "v1", "余角是什么", _entry("和为90度"))
    removed = await cache.invalidate_version("xoe", "v1")
    assert removed > 0
    assert await cache.get("xoe", 1, "v1", "什么是余角") is None
    assert await cache.get("xoe", 1, "v1", "余角是什么") is None


def test_hashing_embedder_is_normalized_and_deterministic():
    embedder = HashingEmbedder()
    first = embedder.embed("什么是余角")
    second = embedder.embed("什么是余角")
    assert first == second
    assert abs(sum(v * v for v in first) - 1.0) < 1e-6
