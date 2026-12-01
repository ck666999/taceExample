"""阅卷仓储：分片任务、批改结果、复核与成绩聚合的 SQL 集中在此。"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from app.modules.exam.models import AnswerRecord, Exam, ExamParticipant, PaperQuestion
from app.modules.grading.models import GradingReviewLog, GradingTask
from app.modules.identity.models import SysUser
from app.modules.platform.models import AiTask
from app.modules.question.models import KnowledgePoint
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession


class GradingRepository(Protocol):
    async def get_exam(self, tenant_id: int, exam_id: int) -> Exam | None: ...

    async def get_paper_questions(self, tenant_id: int, paper_id: int) -> list[PaperQuestion]: ...

    async def count_answers(self, tenant_id: int, exam_id: int) -> int: ...

    async def list_question_answers(
        self, tenant_id: int, exam_id: int, question_id: int
    ) -> list[AnswerRecord]: ...

    async def list_exam_answers(self, tenant_id: int, exam_id: int) -> list[AnswerRecord]: ...

    async def get_answer(
        self, tenant_id: int, exam_id: int, answer_id: int
    ) -> AnswerRecord | None: ...

    async def list_tasks(self, tenant_id: int, exam_id: int) -> list[GradingTask]: ...

    async def ensure_task(
        self,
        tenant_id: int,
        exam_id: int,
        question_id: int,
        shard_no: int,
        total_cnt: int,
    ) -> GradingTask: ...

    async def update_task(self, tenant_id: int, task_id: int, **values: Any) -> None: ...

    async def list_review_answers(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        page: int,
        page_size: int,
        question_id: int | None = None,
        student_id: int | None = None,
        max_confidence: float | None = None,
    ) -> tuple[list[AnswerRecord], int]: ...

    async def get_participant(
        self, tenant_id: int, exam_id: int, student_id: int
    ) -> ExamParticipant | None: ...

    async def list_knowledge_names(self, tenant_id: int, kp_ids: list[int]) -> dict[int, str]: ...

    async def set_exam_status(
        self,
        tenant_id: int,
        exam_id: int,
        status: str,
        graded_at: datetime | None,
    ) -> None: ...

    async def update_answer_auto(self, tenant_id: int, answer_id: int, **values: Any) -> None: ...

    async def update_answer_manual(self, tenant_id: int, answer_id: int, **values: Any) -> None: ...

    async def add_review_log(
        self,
        tenant_id: int,
        *,
        answer_id: int,
        before_score: Decimal | None,
        after_score: Decimal,
        reason: str,
        operator_id: int,
    ) -> None: ...

    async def recompute_total(self, tenant_id: int, exam_id: int, student_id: int) -> None: ...

    async def list_score_rows(self, tenant_id: int, exam_id: int) -> list[Any]: ...

    async def get_ai_task(self, tenant_id: int, biz_key: str) -> AiTask | None: ...

    async def commit(self) -> None: ...


class SqlAlchemyGradingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_exam(self, tenant_id: int, exam_id: int) -> Exam | None:
        stmt = select(Exam).where(
            Exam.id == exam_id,
            Exam.tenant_id == tenant_id,
            Exam.deleted == 0,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_paper_questions(self, tenant_id: int, paper_id: int) -> list[PaperQuestion]:
        stmt = (
            select(PaperQuestion)
            .where(
                PaperQuestion.tenant_id == tenant_id,
                PaperQuestion.paper_id == paper_id,
            )
            .order_by(PaperQuestion.sort_no)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_answers(self, tenant_id: int, exam_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(AnswerRecord)
            .where(
                AnswerRecord.tenant_id == tenant_id,
                AnswerRecord.exam_id == exam_id,
                AnswerRecord.deleted == 0,
            )
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def list_question_answers(
        self, tenant_id: int, exam_id: int, question_id: int
    ) -> list[AnswerRecord]:
        stmt = (
            select(AnswerRecord)
            .where(
                AnswerRecord.tenant_id == tenant_id,
                AnswerRecord.exam_id == exam_id,
                AnswerRecord.question_id == question_id,
                AnswerRecord.deleted == 0,
            )
            .order_by(AnswerRecord.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_exam_answers(self, tenant_id: int, exam_id: int) -> list[AnswerRecord]:
        stmt = (
            select(AnswerRecord)
            .where(
                AnswerRecord.tenant_id == tenant_id,
                AnswerRecord.exam_id == exam_id,
                AnswerRecord.deleted == 0,
            )
            .order_by(AnswerRecord.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_answer(self, tenant_id: int, exam_id: int, answer_id: int) -> AnswerRecord | None:
        stmt = select(AnswerRecord).where(
            AnswerRecord.id == answer_id,
            AnswerRecord.tenant_id == tenant_id,
            AnswerRecord.exam_id == exam_id,
            AnswerRecord.deleted == 0,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_tasks(self, tenant_id: int, exam_id: int) -> list[GradingTask]:
        stmt = (
            select(GradingTask)
            .where(
                GradingTask.tenant_id == tenant_id,
                GradingTask.exam_id == exam_id,
                GradingTask.deleted == 0,
            )
            .order_by(GradingTask.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def ensure_task(
        self,
        tenant_id: int,
        exam_id: int,
        question_id: int,
        shard_no: int,
        total_cnt: int,
    ) -> GradingTask:
        stmt = select(GradingTask).where(
            GradingTask.tenant_id == tenant_id,
            GradingTask.exam_id == exam_id,
            GradingTask.question_id == question_id,
            GradingTask.shard_no == shard_no,
            GradingTask.deleted == 0,
        )
        task = (await self._session.execute(stmt)).scalar_one_or_none()
        if task is not None:
            return task
        task = GradingTask(
            tenant_id=tenant_id,
            exam_id=exam_id,
            question_id=question_id,
            shard_no=shard_no,
            status="PENDING",
            total_cnt=total_cnt,
        )
        self._session.add(task)
        await self._session.flush()
        await self._session.refresh(task)
        return task

    async def update_task(self, tenant_id: int, task_id: int, **values: Any) -> None:
        await self._session.execute(
            update(GradingTask)
            .where(GradingTask.id == task_id, GradingTask.tenant_id == tenant_id)
            .values(**values)
        )

    async def list_review_answers(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        page: int,
        page_size: int,
        question_id: int | None = None,
        student_id: int | None = None,
        max_confidence: float | None = None,
    ) -> tuple[list[AnswerRecord], int]:
        conditions = [
            AnswerRecord.tenant_id == tenant_id,
            AnswerRecord.exam_id == exam_id,
            AnswerRecord.grading_status == "NEEDS_REVIEW",
            AnswerRecord.deleted == 0,
        ]
        if question_id is not None:
            conditions.append(AnswerRecord.question_id == question_id)
        if student_id is not None:
            conditions.append(AnswerRecord.student_id == student_id)
        if max_confidence is not None:
            conditions.append(AnswerRecord.confidence <= Decimal(str(max_confidence)))
        total = (
            await self._session.execute(
                select(func.count()).select_from(AnswerRecord).where(*conditions)
            )
        ).scalar_one()
        stmt = (
            select(AnswerRecord)
            .where(*conditions)
            .order_by(AnswerRecord.created_at, AnswerRecord.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return rows, int(total)

    async def get_participant(
        self, tenant_id: int, exam_id: int, student_id: int
    ) -> ExamParticipant | None:
        stmt = select(ExamParticipant).where(
            ExamParticipant.tenant_id == tenant_id,
            ExamParticipant.exam_id == exam_id,
            ExamParticipant.student_id == student_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_knowledge_names(self, tenant_id: int, kp_ids: list[int]) -> dict[int, str]:
        if not kp_ids:
            return {}
        stmt = select(KnowledgePoint.id, KnowledgePoint.name).where(
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.id.in_(kp_ids),
            KnowledgePoint.deleted == 0,
        )
        return {int(row[0]): str(row[1]) for row in (await self._session.execute(stmt)).all()}

    async def set_exam_status(
        self,
        tenant_id: int,
        exam_id: int,
        status: str,
        graded_at: datetime | None,
    ) -> None:
        await self._session.execute(
            update(Exam)
            .where(Exam.id == exam_id, Exam.tenant_id == tenant_id)
            .values(status=status, graded_at=graded_at)
        )

    async def update_answer_auto(self, tenant_id: int, answer_id: int, **values: Any) -> None:
        await self._session.execute(
            update(AnswerRecord)
            .where(
                AnswerRecord.id == answer_id,
                AnswerRecord.tenant_id == tenant_id,
                AnswerRecord.grading_status != "REVIEWED",
            )
            .values(**values)
        )

    async def update_answer_manual(self, tenant_id: int, answer_id: int, **values: Any) -> None:
        await self._session.execute(
            update(AnswerRecord)
            .where(
                AnswerRecord.id == answer_id,
                AnswerRecord.tenant_id == tenant_id,
            )
            .values(**values)
        )

    async def add_review_log(
        self,
        tenant_id: int,
        *,
        answer_id: int,
        before_score: Decimal | None,
        after_score: Decimal,
        reason: str,
        operator_id: int,
    ) -> None:
        self._session.add(
            GradingReviewLog(
                tenant_id=tenant_id,
                answer_id=answer_id,
                before_score=before_score,
                after_score=after_score,
                reason=reason,
                operator_id=operator_id,
            )
        )
        await self._session.flush()

    async def recompute_total(self, tenant_id: int, exam_id: int, student_id: int) -> None:
        stmt = select(func.coalesce(func.sum(AnswerRecord.score), 0)).where(
            AnswerRecord.tenant_id == tenant_id,
            AnswerRecord.exam_id == exam_id,
            AnswerRecord.student_id == student_id,
            AnswerRecord.deleted == 0,
        )
        total = (await self._session.execute(stmt)).scalar_one()
        await self._session.execute(
            update(ExamParticipant)
            .where(
                ExamParticipant.tenant_id == tenant_id,
                ExamParticipant.exam_id == exam_id,
                ExamParticipant.student_id == student_id,
            )
            .values(total_score=Decimal(str(total)).quantize(Decimal("0.01")))
        )

    async def list_score_rows(self, tenant_id: int, exam_id: int) -> list[Any]:
        stmt = (
            select(
                ExamParticipant.student_id,
                SysUser.name,
                ExamParticipant.status,
                ExamParticipant.submitted_at,
                ExamParticipant.total_score,
            )
            .join(
                SysUser,
                (SysUser.id == ExamParticipant.student_id)
                & (SysUser.tenant_id == tenant_id)
                & (SysUser.deleted == 0),
            )
            .where(
                ExamParticipant.tenant_id == tenant_id,
                ExamParticipant.exam_id == exam_id,
            )
            .order_by(ExamParticipant.id)
        )
        return list((await self._session.execute(stmt)).all())

    async def get_ai_task(self, tenant_id: int, biz_key: str) -> AiTask | None:
        stmt = select(AiTask).where(
            AiTask.tenant_id == tenant_id,
            AiTask.biz_key == biz_key,
            AiTask.deleted == 0,
        )
        return (await self._session.execute(stmt)).scalars().first()

    async def commit(self) -> None:
        await self._session.commit()
