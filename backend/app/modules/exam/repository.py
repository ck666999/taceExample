"""试卷与考试仓储：SQL 与租户过滤集中在此，应用层只依赖协议。"""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from app.modules.exam.models import (
    AnswerRecord,
    Exam,
    ExamParticipant,
    Paper,
    PaperQuestion,
)
from app.modules.exam.schemas import (
    ExamOut,
    ExamStatus,
    PaperOut,
    PaperQuestionOut,
    PaperStatus,
    ParticipantOut,
)
from app.modules.identity.models import SysUser
from app.modules.platform.models import AuditLog
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession


class ExamRepository(Protocol):
    async def create_paper(
        self,
        tenant_id: int,
        *,
        name: str,
        description: str | None,
        grade: str,
        subject: str,
        created_by: int | None,
    ) -> PaperOut: ...

    async def get_paper(self, tenant_id: int, paper_id: int) -> PaperOut | None: ...

    async def search_papers(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[PaperOut], int]: ...

    async def list_my_exams(
        self, tenant_id: int, student_id: int, *, page: int, page_size: int
    ) -> tuple[list[tuple[Exam, ExamParticipant]], int]: ...

    async def update_paper(
        self,
        tenant_id: int,
        paper_id: int,
        *,
        name: str,
        description: str | None,
        grade: str,
        subject: str,
    ) -> None: ...

    async def set_paper_status(self, tenant_id: int, paper_id: int, status: str) -> None: ...

    async def soft_delete_paper(self, tenant_id: int, paper_id: int) -> None: ...

    async def has_ongoing_exam(self, tenant_id: int, paper_id: int) -> bool: ...

    async def replace_questions(
        self, tenant_id: int, paper_id: int, rows: list[dict[str, Any]]
    ) -> None: ...

    async def update_paper_totals(
        self, tenant_id: int, paper_id: int, total_score: Decimal, question_count: int
    ) -> None: ...

    async def get_paper_question_rows(
        self, tenant_id: int, paper_id: int
    ) -> list[PaperQuestion]: ...

    async def create_exam(
        self,
        tenant_id: int,
        *,
        paper_id: int,
        name: str,
        start_at: datetime | None,
        end_at: datetime | None,
        duration_minutes: int,
        grade: str | None,
        created_by: int | None,
    ) -> ExamOut: ...

    async def get_exam(self, tenant_id: int, exam_id: int) -> ExamOut | None: ...

    async def get_exam_duration(self, tenant_id: int, exam_id: int) -> int: ...

    async def search_exams(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[ExamOut], int]: ...

    async def update_exam_status(self, tenant_id: int, exam_id: int, status: str) -> None: ...

    async def update_exam(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        name: str,
        start_at: datetime | None,
        end_at: datetime | None,
        duration_minutes: int,
    ) -> None: ...

    async def soft_delete_exam(self, tenant_id: int, exam_id: int) -> None: ...

    async def replace_participants(
        self, tenant_id: int, exam_id: int, student_ids: Iterable[int]
    ) -> None: ...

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

    async def list_participants(
        self, tenant_id: int, exam_id: int, *, page: int, page_size: int
    ) -> tuple[list[ParticipantOut], int]: ...

    async def get_participant(
        self, tenant_id: int, exam_id: int, student_id: int
    ) -> ExamParticipant | None: ...

    async def existing_user_ids(self, tenant_id: int, student_ids: Iterable[int]) -> set[int]: ...

    async def insert_answers(
        self,
        tenant_id: int,
        *,
        exam_id: int,
        student_id: int,
        rows: list[dict[str, Any]],
        submit_id: str,
    ) -> None: ...

    async def mark_participant_submitted(
        self, tenant_id: int, exam_id: int, student_id: int, submitted_at: datetime
    ) -> None: ...

    async def commit(self) -> None: ...


def _paper_out(paper: Paper, rows: list[PaperQuestion]) -> PaperOut:
    return PaperOut(
        id=paper.id,
        name=paper.name,
        description=paper.description,
        grade=paper.grade_code,
        subject=paper.subject_code,
        total_score=float(paper.total_score),
        status=PaperStatus(paper.status),
        questions=[
            PaperQuestionOut(
                question_id=row.question_id,
                score=float(row.score),
                sort_no=row.sort_no,
            )
            for row in rows
        ],
    )


def _exam_out(exam: Exam) -> ExamOut:
    return ExamOut(
        id=exam.id,
        paper_id=exam.paper_id,
        name=exam.name,
        status=ExamStatus(exam.status),
        start_at=exam.start_at,
        end_at=exam.end_at,
    )


class SqlAlchemyExamRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _paper_rows(self, tenant_id: int, paper_id: int) -> list[PaperQuestion]:
        stmt = (
            select(PaperQuestion)
            .where(PaperQuestion.tenant_id == tenant_id, PaperQuestion.paper_id == paper_id)
            .order_by(PaperQuestion.sort_no)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create_paper(
        self,
        tenant_id: int,
        *,
        name: str,
        description: str | None,
        grade: str,
        subject: str,
        created_by: int | None,
    ) -> PaperOut:
        paper = Paper(
            tenant_id=tenant_id,
            name=name,
            description=description,
            grade_code=grade,
            subject_code=subject,
            total_score=Decimal("0.00"),
            question_count=0,
            status=PaperStatus.DRAFT.value,
            created_by=created_by,
        )
        self._session.add(paper)
        await self._session.flush()
        await self._session.refresh(paper)
        return _paper_out(paper, [])

    async def get_paper(self, tenant_id: int, paper_id: int) -> PaperOut | None:
        stmt = select(Paper).where(
            Paper.id == paper_id,
            Paper.tenant_id == tenant_id,
            Paper.deleted == 0,
        )
        paper = (await self._session.execute(stmt)).scalar_one_or_none()
        if paper is None:
            return None
        return _paper_out(paper, await self._paper_rows(tenant_id, paper_id))

    async def update_paper(
        self,
        tenant_id: int,
        paper_id: int,
        *,
        name: str,
        description: str | None,
        grade: str,
        subject: str,
    ) -> None:
        await self._session.execute(
            update(Paper)
            .where(Paper.id == paper_id, Paper.tenant_id == tenant_id)
            .values(
                name=name,
                description=description,
                grade_code=grade,
                subject_code=subject,
            )
        )

    async def set_paper_status(self, tenant_id: int, paper_id: int, status: str) -> None:
        await self._session.execute(
            update(Paper)
            .where(Paper.id == paper_id, Paper.tenant_id == tenant_id)
            .values(status=status)
        )

    async def soft_delete_paper(self, tenant_id: int, paper_id: int) -> None:
        await self._session.execute(
            update(Paper)
            .where(Paper.id == paper_id, Paper.tenant_id == tenant_id)
            .values(deleted=1)
        )

    async def has_ongoing_exam(self, tenant_id: int, paper_id: int) -> bool:
        stmt = (
            select(Exam.id)
            .where(
                Exam.tenant_id == tenant_id,
                Exam.deleted == 0,
                Exam.paper_id == paper_id,
                Exam.status == ExamStatus.ONGOING.value,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def replace_questions(
        self, tenant_id: int, paper_id: int, rows: list[dict[str, Any]]
    ) -> None:
        await self._session.execute(
            delete(PaperQuestion).where(
                PaperQuestion.tenant_id == tenant_id,
                PaperQuestion.paper_id == paper_id,
            )
        )
        for row in rows:
            self._session.add(
                PaperQuestion(
                    tenant_id=tenant_id,
                    paper_id=paper_id,
                    question_id=row["question_id"],
                    score=row["score"],
                    sort_no=row["sort_no"],
                    snapshot=row["snapshot"],
                    snapshot_hash=row["snapshot_hash"],
                )
            )
        await self._session.flush()

    async def update_paper_totals(
        self, tenant_id: int, paper_id: int, total_score: Decimal, question_count: int
    ) -> None:
        await self._session.execute(
            update(Paper)
            .where(Paper.id == paper_id, Paper.tenant_id == tenant_id)
            .values(total_score=total_score, question_count=question_count)
        )

    async def get_paper_question_rows(self, tenant_id: int, paper_id: int) -> list[PaperQuestion]:
        return await self._paper_rows(tenant_id, paper_id)

    async def create_exam(
        self,
        tenant_id: int,
        *,
        paper_id: int,
        name: str,
        start_at: datetime | None,
        end_at: datetime | None,
        duration_minutes: int,
        grade: str | None,
        created_by: int | None,
    ) -> ExamOut:
        exam = Exam(
            tenant_id=tenant_id,
            paper_id=paper_id,
            name=name,
            status=ExamStatus.CREATED.value,
            start_at=start_at,
            end_at=end_at,
            duration_minutes=duration_minutes,
            grade_code=grade,
            created_by=created_by,
        )
        self._session.add(exam)
        await self._session.flush()
        await self._session.refresh(exam)
        return _exam_out(exam)

    async def get_exam(self, tenant_id: int, exam_id: int) -> ExamOut | None:
        stmt = select(Exam).where(
            Exam.id == exam_id,
            Exam.tenant_id == tenant_id,
            Exam.deleted == 0,
        )
        exam = (await self._session.execute(stmt)).scalar_one_or_none()
        return None if exam is None else _exam_out(exam)

    async def search_papers(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[PaperOut], int]:
        conditions = [Paper.tenant_id == tenant_id, Paper.deleted == 0]
        if status:
            conditions.append(Paper.status == status)
        if keyword:
            conditions.append(Paper.name.contains(keyword))

        total = (
            await self._session.execute(select(func.count()).select_from(Paper).where(*conditions))
        ).scalar_one()
        rows = (
            (
                await self._session.execute(
                    select(Paper)
                    .where(*conditions)
                    .order_by(Paper.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return [_paper_out(row, []) for row in rows], int(total)

    async def list_my_exams(
        self, tenant_id: int, student_id: int, *, page: int, page_size: int
    ) -> tuple[list[tuple[Exam, ExamParticipant]], int]:
        conditions = [
            Exam.tenant_id == tenant_id,
            Exam.deleted == 0,
            ExamParticipant.tenant_id == tenant_id,
            ExamParticipant.student_id == student_id,
        ]
        total = (
            await self._session.execute(
                select(func.count())
                .select_from(Exam)
                .join(ExamParticipant, ExamParticipant.exam_id == Exam.id)
                .where(*conditions)
            )
        ).scalar_one()
        rows = (
            await self._session.execute(
                select(Exam, ExamParticipant)
                .join(ExamParticipant, ExamParticipant.exam_id == Exam.id)
                .where(*conditions)
                .order_by(Exam.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [(row[0], row[1]) for row in rows], int(total)

    async def get_exam_duration(self, tenant_id: int, exam_id: int) -> int:
        stmt = select(Exam.duration_minutes).where(
            Exam.id == exam_id,
            Exam.tenant_id == tenant_id,
            Exam.deleted == 0,
        )
        value = (await self._session.execute(stmt)).scalar_one_or_none()
        return int(value or 0)

    async def search_exams(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[ExamOut], int]:
        conditions = [Exam.tenant_id == tenant_id, Exam.deleted == 0]
        if status:
            conditions.append(Exam.status == status)
        if keyword:
            conditions.append(Exam.name.contains(keyword))

        total = (
            await self._session.execute(select(func.count()).select_from(Exam).where(*conditions))
        ).scalar_one()
        stmt = (
            select(Exam)
            .where(*conditions)
            .order_by(Exam.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_exam_out(row) for row in rows], int(total)

    async def update_exam_status(self, tenant_id: int, exam_id: int, status: str) -> None:
        await self._session.execute(
            update(Exam)
            .where(Exam.id == exam_id, Exam.tenant_id == tenant_id)
            .values(status=status)
        )

    async def update_exam(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        name: str,
        start_at: datetime | None,
        end_at: datetime | None,
        duration_minutes: int,
    ) -> None:
        await self._session.execute(
            update(Exam)
            .where(Exam.id == exam_id, Exam.tenant_id == tenant_id)
            .values(
                name=name,
                start_at=start_at,
                end_at=end_at,
                duration_minutes=duration_minutes,
            )
        )

    async def soft_delete_exam(self, tenant_id: int, exam_id: int) -> None:
        await self._session.execute(
            update(Exam).where(Exam.id == exam_id, Exam.tenant_id == tenant_id).values(deleted=1)
        )

    async def replace_participants(
        self, tenant_id: int, exam_id: int, student_ids: Iterable[int]
    ) -> None:
        await self._session.execute(
            delete(ExamParticipant).where(
                ExamParticipant.tenant_id == tenant_id,
                ExamParticipant.exam_id == exam_id,
            )
        )
        for student_id in student_ids:
            self._session.add(
                ExamParticipant(
                    tenant_id=tenant_id,
                    exam_id=exam_id,
                    student_id=student_id,
                    status="ASSIGNED",
                )
            )
        await self._session.flush()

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
                target_type="EXAM",
                target_id=target_id,
                before_json=before,
                after_json=after,
            )
        )
        await self._session.flush()

    async def list_participants(
        self, tenant_id: int, exam_id: int, *, page: int, page_size: int
    ) -> tuple[list[ParticipantOut], int]:
        base = (
            ExamParticipant.tenant_id == tenant_id,
            ExamParticipant.exam_id == exam_id,
        )
        total = (
            await self._session.execute(
                select(func.count()).select_from(ExamParticipant).where(*base)
            )
        ).scalar_one()
        stmt = (
            select(ExamParticipant.student_id, SysUser.name, SysUser.class_code)
            .join(
                SysUser,
                (SysUser.id == ExamParticipant.student_id)
                & (SysUser.tenant_id == tenant_id)
                & (SysUser.deleted == 0),
            )
            .where(*base)
            .order_by(ExamParticipant.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self._session.execute(stmt)).all()
        items = [
            ParticipantOut(student_id=row.student_id, name=row.name, class_code=row.class_code)
            for row in rows
        ]
        return items, int(total)

    async def get_participant(
        self, tenant_id: int, exam_id: int, student_id: int
    ) -> ExamParticipant | None:
        stmt = select(ExamParticipant).where(
            ExamParticipant.tenant_id == tenant_id,
            ExamParticipant.exam_id == exam_id,
            ExamParticipant.student_id == student_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def existing_user_ids(self, tenant_id: int, student_ids: Iterable[int]) -> set[int]:
        ids = list(student_ids)
        if not ids:
            return set()
        stmt = select(SysUser.id).where(
            SysUser.tenant_id == tenant_id,
            SysUser.deleted == 0,
            SysUser.id.in_(ids),
        )
        return {int(value) for value in (await self._session.execute(stmt)).scalars().all()}

    async def insert_answers(
        self,
        tenant_id: int,
        *,
        exam_id: int,
        student_id: int,
        rows: list[dict[str, Any]],
        submit_id: str,
    ) -> None:
        for row in rows:
            self._session.add(
                AnswerRecord(
                    tenant_id=tenant_id,
                    exam_id=exam_id,
                    student_id=student_id,
                    question_id=row["question_id"],
                    answer=row["answer"],
                    duration_ms=row.get("duration_ms"),
                    change_cnt=row.get("change_cnt", 0),
                    max_score=row["max_score"],
                    grading_status="PENDING",
                    submit_id=submit_id,
                )
            )
        await self._session.flush()

    async def mark_participant_submitted(
        self, tenant_id: int, exam_id: int, student_id: int, submitted_at: datetime
    ) -> None:
        await self._session.execute(
            update(ExamParticipant)
            .where(
                ExamParticipant.tenant_id == tenant_id,
                ExamParticipant.exam_id == exam_id,
                ExamParticipant.student_id == student_id,
            )
            .values(status="SUBMITTED", submitted_at=submitted_at)
        )

    async def commit(self) -> None:
        await self._session.commit()
