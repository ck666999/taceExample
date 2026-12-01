"""R5 向量 RAG — Repository 层（question / knowledge_point → Chroma 同步）。

提供：
- `index_all()`  — 把全部 question / knowledge_point 写向向量库（幂等，按 id upsert）
- `index_one()`  — 单条新增/更新
- `remove_one()` — 单条删除
"""

from __future__ import annotations

import structlog
from app.infrastructure.db.session import SessionFactory
from app.modules.knowledge.vector_store import VectorStore
from app.modules.question.models import KnowledgePoint, Question
from sqlalchemy import select

log = structlog.get_logger(__name__)

# 集合名
QUESTION_COL = "questions"
KP_COL = "knowledge_points"


class KnowledgeRepository:
    def __init__(self, store: VectorStore | None = None) -> None:
        self.store = store or VectorStore()

    async def index_all(self, tenant_id: int | None = None) -> dict[str, int]:
        """批量向量化题库与知识点，返回 {collection: count}。"""
        result: dict[str, int] = {QUESTION_COL: 0, KP_COL: 0}

        if not self.store.available:
            log.warning("chroma_not_available_skip_index")
            return result

        async with SessionFactory() as session:
            # —— 题库 ——
            q_stmt = select(Question).where(Question.lifecycle_status.notin_(["ARCHIVED"]))
            if tenant_id is not None:
                q_stmt = q_stmt.where(Question.tenant_id == tenant_id)
            q_rows = (await session.execute(q_stmt)).scalars().all()

            ids, texts, metas = [], [], []
            for q in q_rows:
                ids.append(f"q-{q.id}")
                texts.append(q.stem or "")
                metas.append(
                    {
                        "tenant_id": q.tenant_id,
                        "source": "question",
                        "grade_code": q.grade_code,
                        "subject_code": q.subject_code,
                        "type_code": q.type_code,
                    }
                )
            if ids:
                # 分批（Chroma upsert 不宜超过 500 条/批）
                batch = 500
                for i in range(0, len(ids), batch):
                    await self.store.upsert(
                        QUESTION_COL, ids[i : i + batch], texts[i : i + batch], metas[i : i + batch]
                    )
                result[QUESTION_COL] = len(ids)

            # —— 知识点 ——
            kp_stmt = select(KnowledgePoint)
            if tenant_id is not None:
                kp_stmt = kp_stmt.where(KnowledgePoint.tenant_id == tenant_id)
            kp_rows = (await session.execute(kp_stmt)).scalars().all()

            ids, texts, metas = [], [], []
            for kp in kp_rows:
                ids.append(f"kp-{kp.id}")
                texts.append(kp.name or "")
                metas.append(
                    {
                        "tenant_id": kp.tenant_id,
                        "source": "knowledge_point",
                        "subject_code": kp.subject_code,
                        "level": kp.level,
                    }
                )
            if ids:
                batch = 500
                for i in range(0, len(ids), batch):
                    await self.store.upsert(
                        KP_COL, ids[i : i + batch], texts[i : i + batch], metas[i : i + batch]
                    )
                result[KP_COL] = len(ids)

        log.info("vector_index_done", **result)
        return result

    async def index_question(self, question: Question) -> None:
        if not self.store.available:
            return
        await self.store.upsert(
            QUESTION_COL,
            ids=[f"q-{question.id}"],
            texts=[question.stem or ""],
            metadatas=[
                {
                    "tenant_id": question.tenant_id,
                    "source": "question",
                    "grade_code": question.grade_code,
                    "subject_code": question.subject_code,
                    "type_code": question.type_code,
                }
            ],
        )

    async def delete_question(self, question_id: int) -> None:
        if not self.store.available:
            return
        await self.store.delete(QUESTION_COL, [f"q-{question_id}"])

    async def status(self) -> dict[str, int]:
        return {
            "questions": await self.store.count(QUESTION_COL),
            "knowledge_points": await self.store.count(KP_COL),
            "available": int(self.store.available),
        }
