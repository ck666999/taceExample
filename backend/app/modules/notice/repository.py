"""通知仓储：可见范围、已读回执与统计查询。"""

from __future__ import annotations

from app.modules.identity.models import SysUser
from app.modules.notice.models import Notice, NoticeRead
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession


def _visible_conditions(tenant_id: int, student: SysUser) -> list:
    conditions = [
        Notice.tenant_id == tenant_id,
        Notice.deleted == 0,
        Notice.status == "PUBLISHED",
    ]
    scope_conditions = [Notice.scope == "ALL"]
    if student.grade_code:
        scope_conditions.append(
            (Notice.scope == "GRADE") & (Notice.grade_code == student.grade_code)
        )
    if student.class_code:
        scope_conditions.append(
            (Notice.scope == "CLASS") & (Notice.class_code == student.class_code)
        )
    conditions.append(or_(*scope_conditions))
    return conditions


async def get_user(session: AsyncSession, tenant_id: int, user_id: int) -> SysUser | None:
    stmt = select(SysUser).where(
        SysUser.id == user_id,
        SysUser.tenant_id == tenant_id,
        SysUser.deleted == 0,
    )
    return (await session.execute(stmt)).scalars().first()


async def list_notices(
    session: AsyncSession,
    tenant_id: int,
    *,
    page: int,
    page_size: int,
    status: str | None = None,
    student: SysUser | None = None,
) -> tuple[list[Notice], int]:
    if student is not None:
        conditions = _visible_conditions(tenant_id, student)
    else:
        conditions = [Notice.tenant_id == tenant_id, Notice.deleted == 0]
        if status:
            conditions.append(Notice.status == status)

    total = (
        await session.execute(select(func.count()).select_from(Notice).where(*conditions))
    ).scalar_one()
    stmt = (
        select(Notice)
        .where(*conditions)
        .order_by(Notice.published_at.desc(), Notice.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars().all()), int(total)


async def get_notice(
    session: AsyncSession,
    tenant_id: int,
    notice_id: int,
    *,
    student: SysUser | None = None,
) -> Notice | None:
    if student is not None:
        conditions = _visible_conditions(tenant_id, student)
    else:
        conditions = [Notice.tenant_id == tenant_id, Notice.deleted == 0]
    stmt = select(Notice).where(Notice.id == notice_id, *conditions)
    return (await session.execute(stmt)).scalars().first()


async def read_ids(
    session: AsyncSession, tenant_id: int, user_id: int, notice_ids: list[int]
) -> set[int]:
    if not notice_ids:
        return set()
    stmt = select(NoticeRead.notice_id).where(
        NoticeRead.tenant_id == tenant_id,
        NoticeRead.user_id == user_id,
        NoticeRead.notice_id.in_(notice_ids),
    )
    return {int(value) for value in (await session.execute(stmt)).scalars().all()}


async def read_counts(
    session: AsyncSession, tenant_id: int, notice_ids: list[int]
) -> dict[int, int]:
    if not notice_ids:
        return {}
    stmt = (
        select(NoticeRead.notice_id, func.count())
        .where(
            NoticeRead.tenant_id == tenant_id,
            NoticeRead.notice_id.in_(notice_ids),
        )
        .group_by(NoticeRead.notice_id)
    )
    return {int(notice_id): int(count) for notice_id, count in (await session.execute(stmt)).all()}


async def find_read(
    session: AsyncSession, tenant_id: int, notice_id: int, user_id: int
) -> NoticeRead | None:
    stmt = select(NoticeRead).where(
        NoticeRead.tenant_id == tenant_id,
        NoticeRead.notice_id == notice_id,
        NoticeRead.user_id == user_id,
    )
    return (await session.execute(stmt)).scalars().first()


async def add_read(session: AsyncSession, tenant_id: int, notice_id: int, user_id: int) -> None:
    session.add(NoticeRead(tenant_id=tenant_id, notice_id=notice_id, user_id=user_id))
    await session.flush()


async def publisher_names(
    session: AsyncSession, tenant_id: int, user_ids: list[int]
) -> dict[int, str]:
    if not user_ids:
        return {}
    stmt = select(SysUser.id, SysUser.name).where(
        SysUser.tenant_id == tenant_id,
        SysUser.id.in_(user_ids),
    )
    return {int(user_id): name for user_id, name in (await session.execute(stmt)).all()}


async def unread_count(session: AsyncSession, tenant_id: int, student: SysUser) -> int:
    conditions = _visible_conditions(tenant_id, student)
    stmt = (
        select(func.count())
        .select_from(Notice)
        .outerjoin(
            NoticeRead,
            (NoticeRead.notice_id == Notice.id)
            & (NoticeRead.tenant_id == Notice.tenant_id)
            & (NoticeRead.user_id == student.id),
        )
        .where(*conditions, NoticeRead.id.is_(None))
    )
    return int((await session.execute(stmt)).scalar_one())
