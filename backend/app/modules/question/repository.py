"""题目仓储：领域依赖协议，SQLAlchemy 实现负责 SQL 与租户过滤。"""

from collections import defaultdict
from typing import Protocol

from app.modules.exam.models import Exam, PaperQuestion
from app.modules.platform.models import AuditLog
from app.modules.question.models import (
    KnowledgePoint,
    Question,
    QuestionKnowledge,
    QuestionOption,
)
from app.modules.question.schemas import (
    OptionOut,
    PublishStatus,
    QualityStatus,
    QuestionOut,
    QuestionSource,
    QuestionType,
)
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession


class QuestionRepository(Protocol):
    async def get(self, tenant_id: int, question_id: int) -> QuestionOut | None: ...

    async def search(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        subject: str | None = None,
        grade: str | None = None,
        type_: str | None = None,
        keyword: str | None = None,
        quality_status: str | None = None,
        ids: list[int] | None = None,
    ) -> tuple[list[QuestionOut], int]: ...

    async def random_pick(
        self,
        tenant_id: int,
        *,
        subject: str,
        grade: str,
        type_: str,
        kp_ids: list[int],
        exclude_ids: list[int],
        min_difficulty: float | None = None,
        max_difficulty: float | None = None,
    ) -> QuestionOut | None: ...

    async def pick_published(
        self,
        tenant_id: int,
        *,
        subject: str,
        grade: str,
        type_: str | None,
        kp_ids: list[int],
        exclude_ids: list[int],
        limit: int,
        min_difficulty: float | None = None,
        max_difficulty: float | None = None,
    ) -> list[QuestionOut]: ...

    async def stats(
        self,
        tenant_id: int,
        *,
        subject: str | None = None,
        grade: str | None = None,
    ) -> dict: ...

    async def options_for_export(
        self, tenant_id: int, question_ids: list[int]
    ) -> dict[int, list[tuple[str, str, int]]]: ...

    async def create(self, tenant_id: int, payload: dict) -> QuestionOut: ...

    async def exists_stem(
        self, tenant_id: int, stem: str, *, exclude_id: int | None = None
    ) -> bool: ...

    async def update_lifecycle(self, tenant_id: int, question_id: int, status: str) -> None: ...

    async def update_quality(self, tenant_id: int, question_id: int, status: str) -> None: ...

    async def update_analysis(self, tenant_id: int, question_id: int, analysis: str) -> None: ...

    async def knowledge_names(self, tenant_id: int, kp_ids: list[int]) -> list[str]: ...

    async def has_ongoing_reference(self, tenant_id: int, question_id: int) -> bool: ...

    async def add_audit(
        self,
        tenant_id: int,
        *,
        operator_id: int | None,
        action: str,
        target_id: int,
        before: dict,
        after: dict,
    ) -> None: ...

    async def soft_delete(self, tenant_id: int, question_id: int) -> None: ...

    async def commit(self) -> None: ...


def _enum_value(value: object) -> str:
    return getattr(value, "value", str(value))


def _random_order(session: AsyncSession):
    """按方言选择随机排序函数，兼顾 MySQL 与 SQLite 测试环境。"""
    bind = session.bind
    dialect = getattr(getattr(bind, "dialect", None), "name", "mysql")
    return func.random() if dialect == "sqlite" else func.rand()


def _to_out(
    question: Question,
    options: list[QuestionOption],
    kp_ids: list[int],
) -> QuestionOut:
    return QuestionOut(
        id=question.id,
        stem=question.stem,
        answer=question.answer,
        analysis=question.analysis,
        grade=question.grade_code,
        subject=question.subject_code,
        type=QuestionType(question.type_code),
        difficulty=float(question.difficulty),
        source=QuestionSource(question.source),
        quality_status=QualityStatus(question.quality_status),
        publish_status=PublishStatus(question.lifecycle_status),
        options=[OptionOut(key=o.opt_key, content=o.content) for o in options],
        kp_ids=kp_ids,
        created_at=question.created_at,
    )


class SqlAlchemyQuestionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _hydrate(self, questions: list[Question]) -> list[QuestionOut]:
        if not questions:
            return []
        ids = [q.id for q in questions]
        opt_rows = (
            (
                await self._session.execute(
                    select(QuestionOption)
                    .where(QuestionOption.question_id.in_(ids))
                    .order_by(QuestionOption.sort_no)
                )
            )
            .scalars()
            .all()
        )
        kp_rows = (
            (
                await self._session.execute(
                    select(QuestionKnowledge).where(QuestionKnowledge.question_id.in_(ids))
                )
            )
            .scalars()
            .all()
        )

        grouped_opts: dict[int, list[QuestionOption]] = defaultdict(list)
        for row in opt_rows:
            grouped_opts[row.question_id].append(row)
        grouped_kps: dict[int, list[int]] = defaultdict(list)
        for row in kp_rows:
            grouped_kps[row.question_id].append(row.kp_id)

        return [_to_out(q, grouped_opts[q.id], grouped_kps[q.id]) for q in questions]

    async def get(self, tenant_id: int, question_id: int) -> QuestionOut | None:
        stmt = select(Question).where(
            Question.id == question_id,
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
        )
        question = (await self._session.execute(stmt)).scalar_one_or_none()
        if question is None:
            return None
        return (await self._hydrate([question]))[0]

    async def search(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        subject: str | None = None,
        grade: str | None = None,
        type_: str | None = None,
        keyword: str | None = None,
        quality_status: str | None = None,
        ids: list[int] | None = None,
    ) -> tuple[list[QuestionOut], int]:
        stmt = select(Question).where(
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
        )
        if ids:
            stmt = stmt.where(Question.id.in_(ids))
        if subject:
            stmt = stmt.where(Question.subject_code == subject)
        if grade:
            stmt = stmt.where(Question.grade_code == grade)
        if type_:
            stmt = stmt.where(Question.type_code == type_)
        if quality_status:
            stmt = stmt.where(Question.quality_status == quality_status)
        if keyword:
            stmt = stmt.where(Question.stem.contains(keyword))

        total = (
            await self._session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        rows = (
            (
                await self._session.execute(
                    stmt.order_by(Question.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return await self._hydrate(list(rows)), int(total)

    async def stats(
        self,
        tenant_id: int,
        *,
        subject: str | None = None,
        grade: str | None = None,
    ) -> dict:
        conditions = [Question.tenant_id == tenant_id, Question.deleted == 0]
        if subject:
            conditions.append(Question.subject_code == subject)
        if grade:
            conditions.append(Question.grade_code == grade)

        async def _group(column) -> dict[str, int]:
            rows = (
                await self._session.execute(
                    select(column, func.count()).where(*conditions).group_by(column)
                )
            ).all()
            return {str(key): int(count) for key, count in rows if key is not None}

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(Question).where(*conditions)
                )
            ).scalar_one()
            or 0
        )
        difficulty = case(
            (Question.difficulty < 0.4, "easy"),
            (Question.difficulty <= 0.7, "medium"),
            else_="hard",
        )
        return {
            "total": total,
            "by_publish_status": await _group(Question.lifecycle_status),
            "by_quality_status": await _group(Question.quality_status),
            "by_type": await _group(Question.type_code),
            "by_difficulty": await _group(difficulty),
        }

    async def options_for_export(
        self, tenant_id: int, question_ids: list[int]
    ) -> dict[int, list[tuple[str, str, int]]]:
        if not question_ids:
            return {}
        rows = (
            (
                await self._session.execute(
                    select(QuestionOption)
                    .where(QuestionOption.question_id.in_(question_ids))
                    .order_by(QuestionOption.question_id, QuestionOption.sort_no)
                )
            )
            .scalars()
            .all()
        )
        grouped: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
        for row in rows:
            grouped[row.question_id].append((row.opt_key, row.content, int(row.is_correct or 0)))
        return grouped

    async def random_pick(
        self,
        tenant_id: int,
        *,
        subject: str,
        grade: str,
        type_: str,
        kp_ids: list[int],
        exclude_ids: list[int],
        min_difficulty: float | None = None,
        max_difficulty: float | None = None,
    ) -> QuestionOut | None:
        stmt = select(Question.id).where(
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
            Question.subject_code == subject,
            Question.grade_code == grade,
            Question.type_code == type_,
            Question.lifecycle_status.in_(["PUBLISHED", "DRAFT"]),
        )
        if exclude_ids:
            stmt = stmt.where(Question.id.notin_(exclude_ids))
        if min_difficulty is not None:
            stmt = stmt.where(Question.difficulty >= min_difficulty)
        if max_difficulty is not None:
            stmt = stmt.where(Question.difficulty <= max_difficulty)
        if kp_ids:
            stmt = stmt.where(
                Question.id.in_(
                    select(QuestionKnowledge.question_id).where(QuestionKnowledge.kp_id.in_(kp_ids))
                )
            )
        # 试点期题量小，ORDER BY RAND() 可接受；题量上万后改为随机 ID 偏移
        question_id = (
            await self._session.execute(stmt.order_by(_random_order(self._session)).limit(1))
        ).scalar_one_or_none()
        if question_id is None:
            return None
        return await self.get(tenant_id, int(question_id))

    async def pick_published(
        self,
        tenant_id: int,
        *,
        subject: str,
        grade: str,
        type_: str | None,
        kp_ids: list[int],
        exclude_ids: list[int],
        limit: int,
        min_difficulty: float | None = None,
        max_difficulty: float | None = None,
    ) -> list[QuestionOut]:
        """规则组卷选卷：只取已发布题目，按条件随机抽取指定数量。"""
        stmt = select(Question).where(
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
            Question.subject_code == subject,
            Question.grade_code == grade,
            Question.lifecycle_status == "PUBLISHED",
        )
        if type_:
            stmt = stmt.where(Question.type_code == type_)
        if exclude_ids:
            stmt = stmt.where(Question.id.notin_(exclude_ids))
        if min_difficulty is not None:
            stmt = stmt.where(Question.difficulty >= min_difficulty)
        if max_difficulty is not None:
            stmt = stmt.where(Question.difficulty <= max_difficulty)
        if kp_ids:
            stmt = stmt.where(
                Question.id.in_(
                    select(QuestionKnowledge.question_id).where(QuestionKnowledge.kp_id.in_(kp_ids))
                )
            )
        rows = (
            (await self._session.execute(stmt.order_by(_random_order(self._session)).limit(limit)))
            .scalars()
            .all()
        )
        return await self._hydrate(list(rows))

    async def create(self, tenant_id: int, payload: dict) -> QuestionOut:
        question = Question(
            tenant_id=tenant_id,
            stem=payload["stem"],
            answer=payload["answer"],
            analysis=payload.get("analysis"),
            grade_code=payload["grade"],
            subject_code=payload["subject"],
            type_code=_enum_value(payload["type"]),
            difficulty=payload.get("difficulty", 0.5),
            source=_enum_value(payload.get("source") or QuestionSource.MANUAL.value),
            src_file_id=payload.get("file_id"),
            quality_status=_enum_value(
                payload.get("quality_status") or QualityStatus.PENDING.value
            ),
            lifecycle_status=_enum_value(
                payload.get("lifecycle_status") or PublishStatus.DRAFT.value
            ),
            created_by=payload.get("created_by"),
        )
        self._session.add(question)
        await self._session.flush()

        for index, option in enumerate(payload.get("options", [])):
            self._session.add(
                QuestionOption(
                    question_id=question.id,
                    opt_key=option["key"],
                    content=option["content"],
                    is_correct=1 if option.get("is_correct") else 0,
                    sort_no=index,
                )
            )
        for kp_id in payload.get("kp_ids", []):
            self._session.add(QuestionKnowledge(question_id=question.id, kp_id=kp_id))

        await self._session.flush()
        await self._session.refresh(question)
        return (await self._hydrate([question]))[0]

    async def exists_stem(
        self, tenant_id: int, stem: str, *, exclude_id: int | None = None
    ) -> bool:
        stmt = select(Question.id).where(
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
            Question.lifecycle_status != PublishStatus.ARCHIVED.value,
            Question.stem == stem,
        )
        if exclude_id is not None:
            stmt = stmt.where(Question.id != exclude_id)
        return (await self._session.execute(stmt.limit(1))).scalar_one_or_none() is not None

    async def update_lifecycle(self, tenant_id: int, question_id: int, status: str) -> None:
        await self._session.execute(
            update(Question)
            .where(Question.id == question_id, Question.tenant_id == tenant_id)
            .values(lifecycle_status=status)
        )

    async def update_quality(self, tenant_id: int, question_id: int, status: str) -> None:
        await self._session.execute(
            update(Question)
            .where(Question.id == question_id, Question.tenant_id == tenant_id)
            .values(quality_status=status)
        )

    async def add_audit(
        self,
        tenant_id: int,
        *,
        operator_id: int | None,
        action: str,
        target_id: int,
        before: dict,
        after: dict,
    ) -> None:
        self._session.add(
            AuditLog(
                tenant_id=tenant_id,
                operator_id=operator_id,
                action=action,
                target_type="QUESTION",
                target_id=target_id,
                before_json=before,
                after_json=after,
            )
        )

    async def update_analysis(self, tenant_id: int, question_id: int, analysis: str) -> None:
        await self._session.execute(
            update(Question)
            .where(
                Question.id == question_id,
                Question.tenant_id == tenant_id,
                Question.deleted == 0,
            )
            .values(analysis=analysis)
        )

    async def knowledge_names(self, tenant_id: int, kp_ids: list[int]) -> list[str]:
        if not kp_ids:
            return []
        stmt = select(KnowledgePoint).where(
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.deleted == 0,
            KnowledgePoint.id.in_(kp_ids),
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        by_id = {row.id: row.name for row in rows}
        return [by_id[kp_id] for kp_id in kp_ids if kp_id in by_id]

    async def has_ongoing_reference(self, tenant_id: int, question_id: int) -> bool:
        stmt = (
            select(Exam.id)
            .join(PaperQuestion, PaperQuestion.paper_id == Exam.paper_id)
            .where(
                Exam.tenant_id == tenant_id,
                Exam.deleted == 0,
                Exam.status == "ONGOING",
                PaperQuestion.tenant_id == tenant_id,
                PaperQuestion.question_id == question_id,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def soft_delete(self, tenant_id: int, question_id: int) -> None:
        await self._session.execute(
            update(Question)
            .where(Question.id == question_id, Question.tenant_id == tenant_id)
            .values(deleted=1)
        )

    async def commit(self) -> None:
        await self._session.commit()
