"""知识点仓储：租户过滤、唯一性、引用检查与软删。"""

from __future__ import annotations

from typing import Protocol

from app.modules.question.models import KnowledgePoint, Question, QuestionKnowledge
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


class KnowledgeRepository(Protocol):
    async def get(self, tenant_id: int, kp_id: int) -> KnowledgePoint | None: ...

    async def list(
        self,
        tenant_id: int,
        *,
        subject: str | None,
        parent_id: int | None,
        keyword: str | None,
        root_only: bool,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[KnowledgePoint], int]: ...

    async def exists_code(
        self, tenant_id: int, code: str, *, exclude_id: int | None = None
    ) -> bool: ...

    async def create(self, tenant_id: int, data: dict) -> KnowledgePoint: ...

    async def update(self, tenant_id: int, kp_id: int, data: dict) -> KnowledgePoint | None: ...

    async def soft_delete(self, tenant_id: int, kp_id: int) -> None: ...

    async def child_count(self, tenant_id: int, kp_id: int) -> int: ...

    async def question_ref_count(self, tenant_id: int, kp_id: int) -> int: ...

    async def commit(self) -> None: ...


class SqlAlchemyKnowledgeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, tenant_id: int, kp_id: int) -> KnowledgePoint | None:
        stmt = select(KnowledgePoint).where(
            KnowledgePoint.id == kp_id,
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.deleted == 0,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list(
        self,
        tenant_id: int,
        *,
        subject: str | None,
        parent_id: int | None,
        keyword: str | None,
        root_only: bool,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[KnowledgePoint], int]:
        base = select(KnowledgePoint).where(
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.deleted == 0,
        )
        if subject:
            base = base.where(KnowledgePoint.subject_code == subject)
        if root_only:
            base = base.where(KnowledgePoint.parent_id.is_(None))
        elif parent_id is not None:
            base = base.where(KnowledgePoint.parent_id == parent_id)
        if keyword:
            base = base.where(KnowledgePoint.name.contains(keyword))

        # 先查总数
        total = int(
            (await self._session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
            or 0
        )
        # 再分页取数据
        offset = max((page - 1), 0) * page_size
        stmt = base.order_by(KnowledgePoint.level, KnowledgePoint.code).offset(offset).limit(page_size)
        rows = (await self._session.execute(stmt)).scalars().all()
        return list(rows), total

    async def exists_code(
        self, tenant_id: int, code: str, *, exclude_id: int | None = None
    ) -> bool:
        stmt = select(KnowledgePoint.id).where(
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.deleted == 0,
            KnowledgePoint.code == code,
        )
        if exclude_id is not None:
            stmt = stmt.where(KnowledgePoint.id != exclude_id)
        return (await self._session.execute(stmt.limit(1))).scalar_one_or_none() is not None

    async def create(self, tenant_id: int, data: dict) -> KnowledgePoint:
        point = KnowledgePoint(
            tenant_id=tenant_id,
            code=data["code"],
            name=data["name"],
            subject_code=data["subject"],
            parent_id=data.get("parent_id"),
            level=data.get("level", 1),
            is_atomic=1 if data.get("is_atomic") else 0,
        )
        self._session.add(point)
        await self._session.flush()
        await self._session.refresh(point)
        return point

    async def update(self, tenant_id: int, kp_id: int, data: dict) -> KnowledgePoint | None:
        point = await self.get(tenant_id, kp_id)
        if point is None:
            return None
        for field in ("code", "name", "parent_id", "level"):
            if field in data and data[field] is not None:
                setattr(point, field, data[field])
        if "parent_id" in data:
            point.parent_id = data["parent_id"]
        if "is_atomic" in data and data["is_atomic"] is not None:
            point.is_atomic = 1 if data["is_atomic"] else 0
        await self._session.flush()
        await self._session.refresh(point)
        return point

    async def soft_delete(self, tenant_id: int, kp_id: int) -> None:
        point = await self.get(tenant_id, kp_id)
        if point is not None:
            point.deleted = 1
            await self._session.flush()

    async def child_count(self, tenant_id: int, kp_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(KnowledgePoint)
            .where(
                KnowledgePoint.tenant_id == tenant_id,
                KnowledgePoint.deleted == 0,
                KnowledgePoint.parent_id == kp_id,
            )
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def question_ref_count(self, tenant_id: int, kp_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(QuestionKnowledge)
            .join(Question, Question.id == QuestionKnowledge.question_id)
            .where(
                QuestionKnowledge.kp_id == kp_id,
                Question.tenant_id == tenant_id,
                Question.deleted == 0,
            )
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def commit(self) -> None:
        await self._session.commit()
