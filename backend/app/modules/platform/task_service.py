"""异步任务用例：幂等创建、查询、列表、重试。"""

from __future__ import annotations

from typing import Any

from app.core.errors import AppError, ErrorCode
from app.modules.platform.models import AiTask
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

RETRYABLE_STATUSES = {"FAILED", "CANCELED"}
ACTIVE_STATUSES = {"PENDING", "RUNNING"}


async def _find_by_biz_key(session: AsyncSession, tenant_id: int, biz_key: str) -> AiTask | None:
    stmt = select(AiTask).where(
        AiTask.tenant_id == tenant_id,
        AiTask.biz_key == biz_key,
        AiTask.deleted == 0,
    )
    return (await session.execute(stmt)).scalars().first()


async def create_task(
    session: AsyncSession,
    *,
    tenant_id: int,
    biz_type: str,
    biz_key: str,
    payload: dict[str, Any] | None = None,
    created_by: int | None = None,
) -> AiTask:
    """按 (tenant_id, biz_key) 幂等创建；已存在时直接返回原任务。"""
    existing = await _find_by_biz_key(session, tenant_id, biz_key)
    if existing is not None:
        return existing

    task = AiTask(
        tenant_id=tenant_id,
        biz_type=biz_type,
        biz_key=biz_key,
        status="PENDING",
        payload_json=payload,
        created_by=created_by,
    )
    session.add(task)
    try:
        await session.commit()
    except IntegrityError:
        # 并发创建时由唯一约束兜底，回滚后返回先落库的那条
        await session.rollback()
        existing = await _find_by_biz_key(session, tenant_id, biz_key)
        if existing is None:
            raise
        return existing

    await session.refresh(task)
    return task


async def get_task(session: AsyncSession, tenant_id: int, task_id: int) -> AiTask:
    stmt = select(AiTask).where(
        AiTask.id == task_id,
        AiTask.tenant_id == tenant_id,
        AiTask.deleted == 0,
    )
    task = (await session.execute(stmt)).scalars().first()
    if task is None:
        raise AppError(ErrorCode.NOT_FOUND, "任务不存在")
    return task


async def list_tasks(
    session: AsyncSession,
    *,
    tenant_id: int,
    status: str | None = None,
    biz_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AiTask], int]:
    conditions = [AiTask.tenant_id == tenant_id, AiTask.deleted == 0]
    if status:
        conditions.append(AiTask.status == status)
    if biz_type:
        conditions.append(AiTask.biz_type == biz_type)

    total = (
        await session.execute(select(func.count()).select_from(AiTask).where(*conditions))
    ).scalar_one()

    stmt = (
        select(AiTask)
        .where(*conditions)
        .order_by(AiTask.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list((await session.execute(stmt)).scalars().all())
    return items, int(total)


async def retry_task(session: AsyncSession, tenant_id: int, task_id: int) -> AiTask:
    """仅允许失败/取消的任务重试，重试后回到 PENDING。"""
    task = await get_task(session, tenant_id, task_id)
    if task.status in ACTIVE_STATUSES:
        raise AppError(ErrorCode.CONFLICT, "任务正在执行，不能重复提交")
    if task.status not in RETRYABLE_STATUSES:
        raise AppError(ErrorCode.CONFLICT, "当前状态不允许重试")

    task.status = "PENDING"
    task.error_msg = None
    task.started_at = None
    task.finished_at = None
    task.retry_cnt += 1
    await session.commit()
    await session.refresh(task)
    return task


async def purge_tasks(session: AsyncSession, tenant_id: int) -> None:
    """测试与运维辅助：清理指定租户任务。"""
    await session.execute(delete(AiTask).where(AiTask.tenant_id == tenant_id))
    await session.commit()
