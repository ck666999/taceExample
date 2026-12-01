"""管理指标总览：使用量、生成量、时延与成本汇总。"""

from __future__ import annotations

from app.modules.exam.models import Exam, Paper
from app.modules.identity.models import SysUser
from app.modules.platform.models import AiCallLog
from app.modules.platform.schemas import Metrics
from app.modules.question.models import Question
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def _count(session: AsyncSession, model: object, *conditions: object) -> int:
    stmt = select(func.count()).select_from(model).where(*conditions)
    return int((await session.execute(stmt)).scalar_one())


async def overview(session: AsyncSession, tenant_id: int) -> Metrics:
    active_users = await _count(
        session,
        SysUser,
        SysUser.tenant_id == tenant_id,
        SysUser.status == 1,
        SysUser.deleted == 0,
    )
    questions_created = await _count(
        session,
        Question,
        Question.tenant_id == tenant_id,
        Question.deleted == 0,
    )
    papers_created = await _count(
        session,
        Paper,
        Paper.tenant_id == tenant_id,
        Paper.deleted == 0,
    )
    exams_graded = await _count(
        session,
        Exam,
        Exam.tenant_id == tenant_id,
        Exam.status == "GRADED",
        Exam.deleted == 0,
    )

    avg_latency, cost = (
        await session.execute(
            select(
                func.coalesce(func.avg(AiCallLog.latency_ms), 0),
                func.coalesce(func.sum(AiCallLog.cost_cny), 0),
            ).where(AiCallLog.tenant_id == tenant_id)
        )
    ).one()

    return Metrics(
        active_users=active_users,
        questions_created=questions_created,
        papers_created=papers_created,
        exams_graded=exams_graded,
        avg_first_token_ms=int(round(float(avg_latency))),
        cost_cny=round(float(cost), 2),
    )
