"""试卷与考试应用服务：用例编排与事务边界，不含 SQL、不含 HTTP 语义。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from app.core.errors import AppError, ErrorCode
from app.modules.exam.repository import ExamRepository
from app.modules.exam.schemas import (
    AssembleItem,
    AssembleMode,
    ExamCreate,
    ExamOut,
    ExamPaperOut,
    ExamQuestionOut,
    ExamStatus,
    ExamUpdate,
    IssueLevel,
    MyExamOut,
    PaperAssembleRequest,
    PaperAssembleResult,
    PaperCreate,
    PaperOut,
    PaperQuestionsRequest,
    PaperStatus,
    PaperValidation,
    ParticipantList,
    ParticipantUpdate,
    SubmitRequest,
    SubmitResult,
    ValidationIssue,
)
from app.modules.question.repository import QuestionRepository
from app.modules.question.schemas import OptionOut, PublishStatus, QuestionOut, QuestionType
from app.shared.idempotency import IdempotencyGuard, fingerprint, get_idempotency_guard
from docx import Document

_SUBMIT_SCOPE = "exams:submit"
_DEFAULT_TOTAL_SCORE = 100.0
_COVERAGE_TARGET = 4


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _snapshot_hash(snapshot: dict) -> str:
    raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _snapshot(question: QuestionOut) -> dict:
    return {
        "question_id": question.id,
        "stem": question.stem,
        "answer": question.answer,
        "analysis": question.analysis,
        "type": question.type.value,
        "difficulty": question.difficulty,
        "options": [{"key": option.key, "content": option.content} for option in question.options],
        "kp_ids": list(question.kp_ids),
    }


def _assemble_item(item: dict) -> AssembleItem:
    snapshot = item["snapshot"] or {}
    return AssembleItem(
        question_id=item["question_id"],
        stem=str(snapshot.get("stem", "")),
        type=QuestionType(str(snapshot.get("type", "SINGLE"))),
        difficulty=float(snapshot.get("difficulty", 0.5)),
        score=float(item["score"]),
        sort_no=int(item["sort_no"]),
        kp_ids=[int(kp_id) for kp_id in snapshot.get("kp_ids", [])],
    )


class ExamService:
    def __init__(
        self,
        repo: ExamRepository,
        question_repo: QuestionRepository,
        guard: IdempotencyGuard | None = None,
    ) -> None:
        self._repo = repo
        self._questions = question_repo
        self._guard = guard

    # ---- 试卷 ----

    async def create_paper(
        self, tenant_id: int, payload: PaperCreate, created_by: int | None = None
    ) -> PaperOut:
        name = payload.name.strip()
        if not name:
            raise AppError(ErrorCode.BAD_REQUEST, "试卷名称不能为空")
        paper = await self._repo.create_paper(
            tenant_id,
            name=name,
            description=(payload.description or "").strip() or None,
            grade=payload.grade,
            subject=payload.subject,
            created_by=created_by,
        )
        await self._repo.commit()
        return paper

    async def get_paper(self, tenant_id: int, paper_id: int) -> PaperOut:
        paper = await self._repo.get_paper(tenant_id, paper_id)
        if paper is None:
            raise AppError(ErrorCode.NOT_FOUND, "试卷不存在")
        return paper

    async def update_paper(self, tenant_id: int, paper_id: int, payload: PaperCreate) -> PaperOut:
        paper = await self.get_paper(tenant_id, paper_id)
        if paper.status != PaperStatus.DRAFT:
            raise AppError(ErrorCode.CONFLICT, "仅草稿试卷可修改")
        name = payload.name.strip()
        if not name:
            raise AppError(ErrorCode.BAD_REQUEST, "试卷名称不能为空")
        await self._repo.update_paper(
            tenant_id,
            paper_id,
            name=name,
            description=(payload.description or "").strip() or None,
            grade=payload.grade,
            subject=payload.subject,
        )
        await self._repo.commit()
        return await self.get_paper(tenant_id, paper_id)

    async def replace_questions(
        self, tenant_id: int, paper_id: int, payload: PaperQuestionsRequest
    ) -> PaperOut:
        paper = await self.get_paper(tenant_id, paper_id)
        if paper.status != PaperStatus.DRAFT:
            raise AppError(ErrorCode.CONFLICT, "已发布试卷不可修改题目")

        items = payload.items
        question_ids = [item.question_id for item in items]
        if len(set(question_ids)) != len(question_ids):
            raise AppError(ErrorCode.CONFLICT, "试卷中存在重复题目")
        sort_nos = sorted(item.sort_no for item in items)
        if sort_nos != list(range(1, len(items) + 1)):
            raise AppError(ErrorCode.BAD_REQUEST, "题序必须从 1 连续递增")

        rows: list[dict] = []
        total_score = Decimal("0.00")
        for item in sorted(items, key=lambda value: value.sort_no):
            question = await self._questions.get(tenant_id, item.question_id)
            if question is None:
                raise AppError(ErrorCode.NOT_FOUND, f"题目 {item.question_id} 不存在")
            # 组卷时不强制要求题目已发布：草稿状态试卷可从 DRAFT / PENDING / PUBLISHED 任意状态题中选。
            # 真正的发布校验在 publish_paper() 中执行——发布试卷那一刻必须所有题都已发布。
            snapshot = _snapshot(question)
            score = _money(item.score)
            total_score += score
            rows.append(
                {
                    "question_id": question.id,
                    "score": score,
                    "sort_no": item.sort_no,
                    "snapshot": snapshot,
                    "snapshot_hash": _snapshot_hash(snapshot),
                }
            )

        await self._repo.replace_questions(tenant_id, paper_id, rows)
        await self._repo.update_paper_totals(tenant_id, paper_id, total_score, len(rows))
        await self._repo.commit()
        return await self.get_paper(tenant_id, paper_id)

    async def assemble(
        self, tenant_id: int, paper_id: int, payload: PaperAssembleRequest
    ) -> PaperAssembleResult:
        """按题型/知识点/难度配比从已发布题库随机选题，可预览或落库。"""
        paper = await self.get_paper(tenant_id, paper_id)
        if not payload.preview and paper.status != PaperStatus.DRAFT:
            raise AppError(ErrorCode.CONFLICT, "仅草稿试卷可规则组卷")

        rows: list[dict] = []
        if payload.mode == AssembleMode.APPEND:
            for row in await self._repo.get_paper_question_rows(tenant_id, paper_id):
                rows.append(
                    {
                        "question_id": row.question_id,
                        "score": row.score,
                        "sort_no": row.sort_no,
                        "snapshot": row.snapshot or {},
                        "snapshot_hash": row.snapshot_hash,
                    }
                )
        selected_ids = {item["question_id"] for item in rows}
        next_sort = len(rows) + 1

        for rule in payload.rules:
            if (
                rule.min_difficulty is not None
                and rule.max_difficulty is not None
                and rule.min_difficulty > rule.max_difficulty
            ):
                raise AppError(ErrorCode.BAD_REQUEST, "难度下限不能大于上限")
            picked = await self._questions.pick_published(
                tenant_id,
                subject=paper.subject,
                grade=paper.grade,
                type_=rule.type.value if rule.type else None,
                kp_ids=rule.kp_ids,
                exclude_ids=sorted(selected_ids),
                limit=rule.count,
                min_difficulty=rule.min_difficulty,
                max_difficulty=rule.max_difficulty,
            )
            if len(picked) < rule.count:
                raise AppError(
                    ErrorCode.BAD_REQUEST,
                    f"当前条件下可用题目不足：需要 {rule.count} 道，实际 {len(picked)} 道",
                )
            score = _money(rule.score)
            for question in picked:
                snapshot = _snapshot(question)
                rows.append(
                    {
                        "question_id": question.id,
                        "score": score,
                        "sort_no": next_sort,
                        "snapshot": snapshot,
                        "snapshot_hash": _snapshot_hash(snapshot),
                    }
                )
                selected_ids.add(question.id)
                next_sort += 1

        items = [_assemble_item(row) for row in rows]
        total_score = sum((row["score"] for row in rows), Decimal("0.00"))
        result = PaperAssembleResult(
            preview=payload.preview,
            paper_id=paper.id,
            items=items,
            total_score=float(total_score),
            question_count=len(items),
        )
        if payload.preview:
            return result

        await self._repo.replace_questions(tenant_id, paper_id, rows)
        await self._repo.update_paper_totals(tenant_id, paper_id, total_score, len(rows))
        await self._repo.commit()
        return result

    async def validate_paper(self, tenant_id: int, paper_id: int) -> PaperValidation:
        paper = await self.get_paper(tenant_id, paper_id)
        rows = await self._repo.get_paper_question_rows(tenant_id, paper_id)
        issues: list[ValidationIssue] = []

        if not rows:
            issues.append(
                ValidationIssue(
                    code="SCORE",
                    level=IssueLevel.ERROR,
                    message="试卷暂无题目",
                )
            )
            return PaperValidation(passed=False, issues=issues)

        counts: dict[int, int] = {}
        for row in rows:
            counts[row.question_id] = counts.get(row.question_id, 0) + 1
        duplicated = [qid for qid, count in counts.items() if count > 1]
        if duplicated:
            issues.append(
                ValidationIssue(
                    code="DUPLICATE",
                    level=IssueLevel.ERROR,
                    message=f"存在重复题目：{duplicated}",
                    question_ids=duplicated,
                )
            )

        covered = sum(1 for row in rows if (row.snapshot or {}).get("kp_ids"))
        if covered < len(rows) or covered < _COVERAGE_TARGET:
            issues.append(
                ValidationIssue(
                    code="COVERAGE",
                    level=IssueLevel.WARN,
                    message=f"知识点覆盖 {covered}/{max(len(rows), _COVERAGE_TARGET)}",
                )
            )

        difficulties = [float((row.snapshot or {}).get("difficulty", 0.5)) for row in rows]
        average = sum(difficulties) / len(difficulties)
        if average < 0.3:
            issues.append(
                ValidationIssue(
                    code="DIFFICULTY",
                    level=IssueLevel.WARN,
                    message=f"难度偏低（平均 {average:.2f}）",
                )
            )
        elif average > 0.8:
            issues.append(
                ValidationIssue(
                    code="DIFFICULTY",
                    level=IssueLevel.WARN,
                    message=f"难度偏高（平均 {average:.2f}）",
                )
            )

        if abs(paper.total_score - _DEFAULT_TOTAL_SCORE) > 1e-6:
            issues.append(
                ValidationIssue(
                    code="SCORE",
                    level=IssueLevel.WARN,
                    message=f"总分 {paper.total_score:g}，与常规满分 100 不一致",
                )
            )

        return PaperValidation(passed=not issues, issues=issues)

    async def publish_paper(self, tenant_id: int, paper_id: int) -> PaperOut:
        paper = await self.get_paper(tenant_id, paper_id)
        if paper.status == PaperStatus.ARCHIVED:
            raise AppError(ErrorCode.CONFLICT, "已作废试卷不能发布")
        if paper.status == PaperStatus.PUBLISHED:
            raise AppError(ErrorCode.CONFLICT, "试卷已发布")
        if not paper.questions:
            raise AppError(ErrorCode.CONFLICT, "试卷暂无题目，不能发布")

        # 发布试卷时强制所有引用题都是 PUBLISHED——
        # 组卷阶段允许选 DRAFT/PENDING 题（方便草稿试卷搭建），
        # 但一旦要发布成可创建考试的试卷，必须题都已经过审核发布。
        for q_ref in paper.questions:
            q = await self._questions.get(tenant_id, q_ref.question_id)
            if q is None or q.publish_status != PublishStatus.PUBLISHED:
                raise AppError(
                    ErrorCode.CONFLICT,
                    f"试卷引用的题目 {q_ref.question_id} 未发布，请先发布题目再发布试卷",
                )

        await self._repo.set_paper_status(tenant_id, paper_id, PaperStatus.PUBLISHED.value)
        await self._repo.commit()
        return await self.get_paper(tenant_id, paper_id)

    async def duplicate_paper(
        self, tenant_id: int, paper_id: int, created_by: int | None = None
    ) -> PaperOut:
        source = await self.get_paper(tenant_id, paper_id)
        if source.status == PaperStatus.ARCHIVED:
            raise AppError(ErrorCode.CONFLICT, "已作废试卷不能复制")
        copy = await self._repo.create_paper(
            tenant_id,
            name=f"{source.name} 副本"[:128],
            description=source.description,
            grade=source.grade,
            subject=source.subject,
            created_by=created_by,
        )
        source_rows = await self._repo.get_paper_question_rows(tenant_id, paper_id)
        if source_rows:
            rows = [
                {
                    "question_id": row.question_id,
                    "score": row.score,
                    "sort_no": row.sort_no,
                    "snapshot": row.snapshot or {},
                    "snapshot_hash": row.snapshot_hash,
                }
                for row in source_rows
            ]
            total = sum((row.score for row in source_rows), Decimal("0.00"))
            await self._repo.replace_questions(tenant_id, copy.id, rows)
            await self._repo.update_paper_totals(tenant_id, copy.id, total, len(rows))
        await self._repo.commit()
        return await self.get_paper(tenant_id, copy.id)

    async def archive_paper(self, tenant_id: int, paper_id: int) -> PaperOut:
        paper = await self.get_paper(tenant_id, paper_id)
        if paper.status == PaperStatus.ARCHIVED:
            raise AppError(ErrorCode.CONFLICT, "试卷已作废")
        if await self._repo.has_ongoing_exam(tenant_id, paper_id):
            raise AppError(ErrorCode.CONFLICT, "试卷被进行中考试引用，不能作废")
        await self._repo.set_paper_status(tenant_id, paper_id, PaperStatus.ARCHIVED.value)
        await self._repo.commit()
        return await self.get_paper(tenant_id, paper_id)

    async def delete_paper(self, tenant_id: int, paper_id: int) -> None:
        paper = await self.get_paper(tenant_id, paper_id)
        if paper.status != PaperStatus.DRAFT:
            raise AppError(ErrorCode.CONFLICT, "仅草稿试卷可删除")
        await self._repo.soft_delete_paper(tenant_id, paper_id)
        await self._repo.commit()

    async def list_papers(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[PaperOut], int]:
        return await self._repo.search_papers(
            tenant_id, page=page, page_size=page_size, status=status, keyword=keyword
        )

    async def export_paper(self, tenant_id: int, paper_id: int, fmt: str) -> tuple[str, bytes]:
        """导出 Word 试卷：只含题干与选项，不含答案与解析（B3-05）。"""
        if (fmt or "").lower() != "docx":
            raise AppError(ErrorCode.BAD_REQUEST, "一期仅支持 docx 格式导出")
        paper = await self.get_paper(tenant_id, paper_id)
        rows = await self._repo.get_paper_question_rows(tenant_id, paper_id)

        document = Document()
        document.add_heading(paper.name, level=1)
        meta = f"年级：{paper.grade}　学科：{paper.subject}　满分：{paper.total_score:g} 分"
        document.add_paragraph(meta)
        if paper.description:
            document.add_paragraph(paper.description)

        for row in rows:
            snapshot = row.snapshot or {}
            document.add_paragraph(
                f"{row.sort_no}. {snapshot.get('stem', '')}（{float(row.score):g} 分）"
            )
            for option in snapshot.get("options", []):
                document.add_paragraph(f"　{option.get('key')}. {option.get('content')}")

        buffer = BytesIO()
        document.save(buffer)
        return f"paper-{paper_id}.docx", buffer.getvalue()

    async def list_my_exams(
        self, tenant_id: int, student_id: int, *, page: int, page_size: int
    ) -> tuple[list[MyExamOut], int]:
        rows, total = await self._repo.list_my_exams(
            tenant_id, student_id, page=page, page_size=page_size
        )
        items = [
            MyExamOut(
                exam_id=exam.id,
                name=exam.name,
                status=ExamStatus(exam.status),
                start_at=exam.start_at,
                end_at=exam.end_at,
                submitted=participant.submitted_at is not None,
                submitted_at=participant.submitted_at,
                total_score=(
                    float(participant.total_score)
                    if exam.status == ExamStatus.GRADED and participant.total_score is not None
                    else None
                ),
            )
            for exam, participant in rows
        ]
        return items, total

    # ---- 考试 ----

    async def create_exam(
        self, tenant_id: int, payload: ExamCreate, created_by: int | None = None
    ) -> ExamOut:
        paper = await self._repo.get_paper(tenant_id, payload.paper_id)
        if paper is None:
            raise AppError(ErrorCode.NOT_FOUND, "试卷不存在")
        if paper.status != PaperStatus.PUBLISHED:
            raise AppError(ErrorCode.CONFLICT, "仅已发布试卷可创建考试")

        start_at = _naive_utc(payload.start_at)
        end_at = _naive_utc(payload.end_at)
        if start_at and end_at:
            if end_at <= start_at:
                raise AppError(ErrorCode.BAD_REQUEST, "结束时间必须晚于开始时间")
            duration_minutes = int((end_at - start_at).total_seconds() // 60)
        else:
            duration_minutes = 0

        name = payload.name.strip()
        if not name:
            raise AppError(ErrorCode.BAD_REQUEST, "考试名称不能为空")

        exam = await self._repo.create_exam(
            tenant_id,
            paper_id=paper.id,
            name=name,
            start_at=start_at,
            end_at=end_at,
            duration_minutes=duration_minutes,
            grade=paper.grade,
            created_by=created_by,
        )
        await self._repo.commit()
        return exam

    async def get_exam(self, tenant_id: int, exam_id: int) -> ExamOut:
        exam = await self._repo.get_exam(tenant_id, exam_id)
        if exam is None:
            raise AppError(ErrorCode.NOT_FOUND, "考试不存在")
        return exam

    async def list_exams(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        keyword: str | None = None,
    ) -> tuple[list[ExamOut], int]:
        return await self._repo.search_exams(
            tenant_id, page=page, page_size=page_size, status=status, keyword=keyword
        )

    async def update_exam(self, tenant_id: int, exam_id: int, payload: ExamUpdate) -> ExamOut:
        exam = await self.get_exam(tenant_id, exam_id)
        if exam.status != ExamStatus.CREATED:
            raise AppError(ErrorCode.CONFLICT, "仅待开始的考试可修改")
        name = payload.name.strip()
        if not name:
            raise AppError(ErrorCode.BAD_REQUEST, "考试名称不能为空")
        start_at = _naive_utc(payload.start_at)
        end_at = _naive_utc(payload.end_at)
        if start_at and end_at:
            if end_at <= start_at:
                raise AppError(ErrorCode.BAD_REQUEST, "结束时间必须晚于开始时间")
            duration_minutes = int((end_at - start_at).total_seconds() // 60)
        else:
            duration_minutes = 0
        await self._repo.update_exam(
            tenant_id,
            exam_id,
            name=name,
            start_at=start_at,
            end_at=end_at,
            duration_minutes=duration_minutes,
        )
        await self._repo.commit()
        return await self.get_exam(tenant_id, exam_id)

    async def start_exam(self, tenant_id: int, exam_id: int) -> ExamOut:
        exam = await self.get_exam(tenant_id, exam_id)
        if exam.status == ExamStatus.ONGOING:
            return exam
        if exam.status != ExamStatus.CREATED:
            raise AppError(ErrorCode.CONFLICT, "当前状态不能开始考试")
        participants = await self._repo.list_participants(tenant_id, exam_id, page=1, page_size=1)
        if not participants[1]:
            raise AppError(ErrorCode.CONFLICT, "应考名单为空，不能开始考试")
        await self._repo.update_exam_status(tenant_id, exam_id, ExamStatus.ONGOING.value)
        await self._repo.commit()
        return await self.get_exam(tenant_id, exam_id)

    async def finish_exam(self, tenant_id: int, exam_id: int) -> ExamOut:
        exam = await self.get_exam(tenant_id, exam_id)
        if exam.status == ExamStatus.FINISHED:
            return exam
        if exam.status == ExamStatus.GRADED:
            raise AppError(ErrorCode.CONFLICT, "考试已出分，不能重复结束")
        if exam.status != ExamStatus.ONGOING:
            raise AppError(ErrorCode.CONFLICT, "考试尚未开始，不能结束")
        await self._repo.update_exam_status(tenant_id, exam_id, ExamStatus.FINISHED.value)
        await self._repo.commit()
        return await self.get_exam(tenant_id, exam_id)

    async def delete_exam(self, tenant_id: int, exam_id: int) -> None:
        exam = await self.get_exam(tenant_id, exam_id)
        if exam.status != ExamStatus.CREATED:
            raise AppError(ErrorCode.CONFLICT, "仅待开始的考试可删除")
        await self._repo.soft_delete_exam(tenant_id, exam_id)
        await self._repo.commit()

    # ---- 应考名单 ----

    async def replace_participants(
        self,
        tenant_id: int,
        exam_id: int,
        payload: ParticipantUpdate,
        operator_id: int | None = None,
    ) -> ParticipantList:
        exam = await self.get_exam(tenant_id, exam_id)
        if exam.status != ExamStatus.CREATED:
            raise AppError(ErrorCode.CONFLICT, "考试已开始，应考名单不可修改")
        now = _now()
        if exam.start_at and now >= exam.start_at:
            raise AppError(ErrorCode.CONFLICT, "考试已开始，应考名单不可修改")

        student_ids = list(dict.fromkeys(payload.student_ids))
        if not student_ids:
            raise AppError(ErrorCode.BAD_REQUEST, "应考名单不能为空")
        existing = await self._repo.existing_user_ids(tenant_id, student_ids)
        missing = [student_id for student_id in student_ids if student_id not in existing]
        if missing:
            raise AppError(ErrorCode.BAD_REQUEST, f"学生不存在：{missing}")

        previous = await self._repo.list_participants(tenant_id, exam_id, page=1, page_size=1000)
        before_ids = [item.student_id for item in previous[0]]
        await self._repo.replace_participants(tenant_id, exam_id, student_ids)
        await self._repo.add_audit(
            tenant_id,
            operator_id=operator_id,
            action="EXAM_PARTICIPANTS_REPLACE",
            target_id=exam_id,
            before={"student_ids": before_ids},
            after={"student_ids": student_ids},
        )
        await self._repo.commit()
        items, total = await self._repo.list_participants(
            tenant_id, exam_id, page=1, page_size=len(student_ids)
        )
        return ParticipantList(items=items, total=total)

    async def list_participants(
        self, tenant_id: int, exam_id: int, *, page: int, page_size: int
    ) -> ParticipantList:
        await self.get_exam(tenant_id, exam_id)
        items, total = await self._repo.list_participants(
            tenant_id, exam_id, page=page, page_size=page_size
        )
        return ParticipantList(items=items, total=total)

    # ---- 学生取卷与提交 ----

    async def get_paper_for_student(
        self, tenant_id: int, exam_id: int, student_id: int
    ) -> ExamPaperOut:
        exam = await self.get_exam(tenant_id, exam_id)
        participant = await self._repo.get_participant(tenant_id, exam_id, student_id)
        if participant is None:
            raise AppError(ErrorCode.FORBIDDEN, "不在本场考试应考名单")

        if exam.status in {ExamStatus.FINISHED, ExamStatus.GRADED}:
            raise AppError(ErrorCode.CONFLICT, "考试已结束")

        now = _now()
        if exam.start_at and now < exam.start_at:
            raise AppError(ErrorCode.FORBIDDEN, "考试未开始")
        if exam.end_at and now > exam.end_at:
            await self._repo.update_exam_status(tenant_id, exam_id, ExamStatus.FINISHED.value)
            await self._repo.commit()
            raise AppError(ErrorCode.CONFLICT, "考试已结束")

        if exam.status == ExamStatus.CREATED:
            await self._repo.update_exam_status(tenant_id, exam_id, ExamStatus.ONGOING.value)
            await self._repo.commit()

        paper = await self._repo.get_paper(tenant_id, exam.paper_id)
        if paper is None:
            raise AppError(ErrorCode.NOT_FOUND, "试卷不存在")
        rows = await self._repo.get_paper_question_rows(tenant_id, exam.paper_id)
        questions = [
            ExamQuestionOut(
                question_id=row.question_id,
                stem=(row.snapshot or {}).get("stem", ""),
                type=QuestionType((row.snapshot or {}).get("type", "SINGLE")),
                score=float(row.score),
                sort_no=row.sort_no,
                options=[
                    OptionOut(key=option["key"], content=option["content"])
                    for option in (row.snapshot or {}).get("options", [])
                ],
            )
            for row in rows
        ]
        duration_minutes = await self._repo.get_exam_duration(tenant_id, exam_id)
        return ExamPaperOut(
            exam_id=exam.id,
            name=exam.name,
            total_score=paper.total_score,
            duration_minutes=duration_minutes,
            questions=questions,
        )

    async def submit(
        self,
        tenant_id: int,
        exam_id: int,
        student_id: int,
        payload: SubmitRequest,
        *,
        idempotency_key: str | None = None,
    ) -> SubmitResult:
        exam = await self.get_exam(tenant_id, exam_id)
        participant = await self._repo.get_participant(tenant_id, exam_id, student_id)
        if participant is None:
            raise AppError(ErrorCode.FORBIDDEN, "不在本场考试应考名单")

        if exam.status in {ExamStatus.FINISHED, ExamStatus.GRADED}:
            raise AppError(ErrorCode.CONFLICT, "考试已结束，不能交卷")

        now = _now()
        if exam.start_at and now < exam.start_at:
            raise AppError(ErrorCode.CONFLICT, "考试未开始，不能交卷")
        if exam.end_at and now > exam.end_at:
            raise AppError(ErrorCode.CONFLICT, "考试已结束，不能交卷")

        rows = await self._repo.get_paper_question_rows(tenant_id, exam.paper_id)
        max_scores = {row.question_id: row.score for row in rows}
        if not max_scores:
            raise AppError(ErrorCode.CONFLICT, "试卷暂无题目")

        seen: set[int] = set()
        for item in payload.answers:
            if item.question_id in seen:
                raise AppError(ErrorCode.BAD_REQUEST, "同一题目不能重复作答")
            seen.add(item.question_id)
            if item.question_id not in max_scores:
                raise AppError(ErrorCode.BAD_REQUEST, "题目不属于本场考试")

        body_fingerprint = fingerprint(payload.model_dump(mode="json"))
        guard = self._guard or get_idempotency_guard()
        if idempotency_key:
            replayed = await guard.reserve(
                _SUBMIT_SCOPE, tenant_id, idempotency_key, body_fingerprint
            )
            if replayed is not None:
                return SubmitResult.model_validate(replayed)

        answer_rows = [
            {
                "question_id": item.question_id,
                "answer": item.answer,
                "duration_ms": item.duration_ms,
                "change_cnt": item.change_cnt,
                "max_score": max_scores[item.question_id],
            }
            for item in payload.answers
        ]
        try:
            if participant.submitted_at is not None:
                raise AppError(ErrorCode.CONFLICT, "已交卷，不能重复提交")
            await self._repo.insert_answers(
                tenant_id,
                exam_id=exam_id,
                student_id=student_id,
                rows=answer_rows,
                submit_id=idempotency_key or uuid4().hex,
            )
            await self._repo.mark_participant_submitted(tenant_id, exam_id, student_id, now)
            await self._repo.commit()
        except Exception:
            if idempotency_key:
                await guard.release(_SUBMIT_SCOPE, tenant_id, idempotency_key)
            raise

        result = SubmitResult(submitted=True, count=len(payload.answers), submitted_at=now)
        if idempotency_key:
            await guard.save(
                _SUBMIT_SCOPE,
                tenant_id,
                idempotency_key,
                body_fingerprint,
                result.model_dump(mode="json"),
            )
        return result
