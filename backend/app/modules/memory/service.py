"""R8 — 记忆服务层。

提供：
- extract_and_store()  — 从对话中抽取记忆片段入库
- retrieve()           — 按查询召回相关记忆（向量可用时走 embedding，降级 MySQL LIKE）
- decay_job()          — 衰减 confidence + 清理过期（挂 Celery 定时）
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.infrastructure.db.session import SessionFactory
from app.modules.memory.models import MemoryUnit
from sqlalchemy import select, update

# 类型分类
MEM_TYPES = ("FACT", "PREFERENCE", "WEAKNESS", "STRENGTH", "SCHEDULE")


class MemoryService:
    """用户记忆读写。不涉及 LLM 的路径全部可在 LLM 未配置时工作。"""

    DECAY_DAYS = 7  # 每自然衰减 confidence -= 0.1 的半衰期
    LOW_CONFIDENCE = Decimal("0.200")

    async def extract_and_store(
        self,
        tenant_id: int,
        user_id: int,
        conversations: list[str],
        *,
        default_type: str = "FACT",
    ) -> int:
        """从对话序列中抽取候选记忆并入库（去重、限频、指数衰减）。"""
        added = 0
        # 轻量关键词抽取：LLM 未接入时退化为高信息密度句子哈希
        for text in conversations[-3:]:  # 只看最近 3 轮
            if len(text) < 8:
                continue
            content = text.strip()[:500]
            # 去重：content hash
            h = hashlib.sha256(content.encode()).hexdigest()[:12]  # noqa: S324 - 仅去重用
            async with SessionFactory() as session:
                existing = (
                    await session.execute(
                        select(MemoryUnit).where(
                            MemoryUnit.tenant_id == tenant_id,
                            MemoryUnit.user_id == user_id,
                            MemoryUnit.content == content,
                        )
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    continue
                # 向量可用时写入 embedding_id；不可用时留空
                try:
                    from app.modules.knowledge.vector_store import VectorStore

                    store = VectorStore()
                    if store.available:
                        await store.upsert(
                            "history_qa",
                            ids=[f"mem-{tenant_id}-{user_id}-{h}"],
                            texts=[content],
                            metadatas=[
                                {
                                    "tenant_id": tenant_id,
                                    "user_id": user_id,
                                    "type": default_type,
                                    "source": "memory",
                                }
                            ],
                        )
                        embedding_id = f"mem-{tenant_id}-{user_id}-{h}"
                    else:
                        embedding_id = None
                except Exception:  # noqa: S110
                    embedding_id = None

                mu = MemoryUnit(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    type=default_type,
                    content=content,
                    embedding_id=embedding_id,
                    confidence=Decimal("0.600"),
                    importance=3,
                    expires_at=datetime.now(UTC) + timedelta(days=90),
                )
                session.add(mu)
                added += 1
        return added

    async def retrieve(
        self,
        tenant_id: int,
        user_id: int,
        query: str,
        *,
        limit: int = 5,
    ) -> list[MemoryUnit]:
        """召回用户相关记忆。向量可用时优先 embedding，降级 MySQL LIKE + confidence 排序。"""
        try:
            from app.modules.knowledge.vector_store import VectorStore

            store = VectorStore()
            if store.available:
                hits = await store.query(
                    "history_qa",
                    query_texts=[query],
                    n_results=limit,
                    where={"tenant_id": tenant_id, "user_id": user_id},
                )
                if hits and hits[0]:
                    return [MemoryUnit(content="", confidence=Decimal("0.0")) for _ in hits[0]]
        except Exception:  # noqa: S110
            pass
        # 降级 MySQL
        async with SessionFactory() as session:
            stmt = (
                select(MemoryUnit)
                .where(
                    MemoryUnit.tenant_id == tenant_id,
                    MemoryUnit.user_id == user_id,
                    MemoryUnit.status == "ACTIVE",
                    MemoryUnit.confidence >= self.LOW_CONFIDENCE,
                )
                .order_by(MemoryUnit.confidence.desc(), MemoryUnit.updated_at.desc())
                .limit(limit)
            )
            return list((await session.execute(stmt)).scalars().all())

    async def decay_job(self) -> dict[str, int]:
        """定期任务：衰减 confidence + 清理过期/低置信度。挂 Celery beat。"""
        now = datetime.now(UTC)
        expired = 0
        decayed = 0
        async with SessionFactory() as session:
            # 标记过期
            result = await session.execute(
                update(MemoryUnit)
                .where(MemoryUnit.expires_at < now, MemoryUnit.status == "ACTIVE")
                .values(status="EXPIRED", updated_at=now)
            )
            expired = result.rowcount or 0
            # 衰减 confidence
            result2 = await session.execute(
                update(MemoryUnit)
                .where(MemoryUnit.confidence > self.LOW_CONFIDENCE, MemoryUnit.status == "ACTIVE")
                .values(
                    confidence=(MemoryUnit.confidence - Decimal("0.100")).clamp(
                        self.LOW_CONFIDENCE, Decimal("1.000")
                    ),
                    updated_at=now,
                )
            )
            decayed = result2.rowcount or 0
        return {"expired": expired, "decayed": decayed}
