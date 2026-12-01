"""R11 成绩雷达图与知识点热力图：按考试聚合单个学生的得分率。

学生只能查看本人（score:self）；教师/管理员可指定 student_id（report:read），
且目标学生必须属于当前租户，避免跨租户越权。
"""

from __future__ import annotations

from typing import Any

from app.core.deps import Principal, require_permissions
from app.core.errors import AppError, ErrorCode
from app.core.permissions import has_permission
from app.core.schemas import ApiResponse
from app.infrastructure.db.session import get_session
from app.modules.exam.models import AnswerRecord, Exam, PaperQuestion
from app.modules.identity.models import SysUser
from app.modules.question.models import KnowledgePoint, Question
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/reports", tags=["成绩"])

_SUBJECTS: tuple[tuple[str, str], ...] = (
    ("MATH", "数学"),
    ("PHY", "物理"),
    ("CHEM", "化学"),
    ("CHIN", "语文"),
    ("EN", "英语"),
)


class RadarPayload(BaseModel):
    exam_id: int
    student_id: int
    dimensions: list[str]
    values: list[float]  # 与 dimensions 一一对应，0~1


async def _resolve_target(
    session: AsyncSession, principal: Principal, student_id: int | None
) -> int:
    """学生只能看本人；教师/管理员可指定学生，且必须属于当前租户。"""
    target = student_id or principal.user_id
    if target == principal.user_id:
        return target
    if not has_permission(principal.roles, "report:read"):
        raise AppError(ErrorCode.FORBIDDEN, "无权限查看他人成绩")
    stmt = select(SysUser.id).where(
        SysUser.id == target,
        SysUser.tenant_id == principal.tenant_id,
        SysUser.deleted == 0,
    )
    if (await session.execute(stmt)).scalar_one_or_none() is None:
        raise AppError(ErrorCode.NOT_FOUND, "学生不存在")
    return target


async def _load_exam(session: AsyncSession, tenant_id: int, exam_id: int) -> Exam:
    stmt = select(Exam).where(
        Exam.id == exam_id,
        Exam.tenant_id == tenant_id,
        Exam.deleted == 0,
    )
    exam = (await session.execute(stmt)).scalar_one_or_none()
    if exam is None:
        raise AppError(ErrorCode.NOT_FOUND, "考试不存在")
    return exam


async def _load_answers(
    session: AsyncSession, tenant_id: int, exam_id: int, student_id: int
) -> dict[int, AnswerRecord]:
    stmt = select(AnswerRecord).where(
        AnswerRecord.tenant_id == tenant_id,
        AnswerRecord.exam_id == exam_id,
        AnswerRecord.student_id == student_id,
        AnswerRecord.deleted == 0,
    )
    return {answer.question_id: answer for answer in (await session.execute(stmt)).scalars()}


@router.get(
    "/{exam_id}/radar",
    response_model=ApiResponse[RadarPayload],
    summary="单次考试学科雷达（5 学科得分率）",
)
async def exam_radar(
    exam_id: int,
    student_id: int | None = Query(default=None, ge=1, description="教师/管理员可指定学生"),
    principal: Principal = Depends(require_permissions("score:self", "report:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[RadarPayload]:
    target = await _resolve_target(session, principal, student_id)
    exam = await _load_exam(session, principal.tenant_id, exam_id)

    rows = (
        await session.execute(
            select(PaperQuestion.question_id, PaperQuestion.score, Question.subject_code)
            .join(Question, Question.id == PaperQuestion.question_id)
            .where(
                PaperQuestion.tenant_id == principal.tenant_id,
                PaperQuestion.paper_id == exam.paper_id,
                Question.tenant_id == principal.tenant_id,
            )
        )
    ).all()
    answers = await _load_answers(session, principal.tenant_id, exam_id, target)

    earned: dict[str, float] = {}
    full: dict[str, float] = {}
    for question_id, max_score, subject_code in rows:
        full[subject_code] = full.get(subject_code, 0.0) + float(max_score)
        record = answers.get(question_id)
        if record is not None and record.score is not None:
            earned[subject_code] = earned.get(subject_code, 0.0) + float(record.score)

    values = [
        round(min(1.0, max(0.0, earned.get(code, 0.0) / full[code])), 3) if full.get(code) else 0.0
        for code, _ in _SUBJECTS
    ]
    return ApiResponse(
        data=RadarPayload(
            exam_id=exam_id,
            student_id=target,
            dimensions=[label for _, label in _SUBJECTS],
            values=values,
        )
    )


@router.get(
    "/{exam_id}/heatmap",
    response_model=ApiResponse[list[dict[str, Any]]],
    summary="知识点热力图：本次考试学生的得分/失分点",
)
async def exam_heatmap(
    exam_id: int,
    student_id: int | None = Query(default=None, ge=1, description="教师/管理员可指定学生"),
    principal: Principal = Depends(require_permissions("score:self", "report:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[list[dict[str, Any]]]:
    target = await _resolve_target(session, principal, student_id)
    exam = await _load_exam(session, principal.tenant_id, exam_id)

    paper_stmt = select(PaperQuestion).where(
        PaperQuestion.tenant_id == principal.tenant_id,
        PaperQuestion.paper_id == exam.paper_id,
    )
    paper_rows = list((await session.execute(paper_stmt)).scalars())
    answers = await _load_answers(session, principal.tenant_id, exam_id, target)

    buckets: dict[int, dict[str, float]] = {}
    for row in paper_rows:
        record = answers.get(row.question_id)
        hit = 1.0 if record is not None and record.is_correct == 1 else 0.0
        for raw_kp_id in (row.snapshot or {}).get("kp_ids") or []:
            try:
                kp_id = int(raw_kp_id)
            except (TypeError, ValueError):
                continue
            bucket = buckets.setdefault(kp_id, {"hits": 0.0, "count": 0.0})
            bucket["hits"] += hit
            bucket["count"] += 1

    names: dict[int, str] = {}
    if buckets:
        name_stmt = select(KnowledgePoint.id, KnowledgePoint.name).where(
            KnowledgePoint.tenant_id == principal.tenant_id,
            KnowledgePoint.deleted == 0,
            KnowledgePoint.id.in_(list(buckets)),
        )
        names = {row[0]: row[1] for row in (await session.execute(name_stmt)).all()}

    out = [
        {
            "kp_id": kp_id,
            "kp_name": names.get(kp_id, f"知识点 #{kp_id}"),
            "correct_rate": round(bucket["hits"] / bucket["count"], 3) if bucket["count"] else 0.0,
        }
        for kp_id, bucket in sorted(
            buckets.items(),
            key=lambda item: item[1]["hits"] / item[1]["count"] if item[1]["count"] else 0.0,
        )
    ]
    return ApiResponse(data=out)
