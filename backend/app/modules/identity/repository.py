"""身份仓储：只做数据访问，不写业务判断。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.modules.identity.models import SysUser
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def find_user_by_account(session: AsyncSession, account: str) -> SysUser | None:
    """按账号查用户。

    假设（一期）：账号全局唯一。若同一账号存在于多个租户，取 id 最小者，
    后续引入租户选择后再改为按 tenant_code 精确匹配。
    """
    stmt = (
        select(SysUser)
        .where(SysUser.account == account, SysUser.deleted == 0)
        .order_by(SysUser.id)
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def find_user_by_id(session: AsyncSession, tenant_id: int, user_id: int) -> SysUser | None:
    stmt = select(SysUser).where(
        SysUser.id == user_id,
        SysUser.tenant_id == tenant_id,
        SysUser.deleted == 0,
    )
    return (await session.execute(stmt)).scalars().first()


async def touch_last_login(session: AsyncSession, user: SysUser) -> None:
    user.last_login_at = datetime.now(UTC).replace(tzinfo=None)
    await session.commit()


async def list_users(
    session: AsyncSession,
    tenant_id: int,
    *,
    page: int,
    page_size: int,
    role: str | None = None,
    status: int | None = None,
    keyword: str | None = None,
    class_code: str | None = None,
) -> tuple[list[SysUser], int]:
    conditions = [SysUser.tenant_id == tenant_id, SysUser.deleted == 0]
    if role:
        conditions.append(SysUser.role_code == role)
    if status is not None:
        conditions.append(SysUser.status == status)
    if class_code:
        conditions.append(SysUser.class_code == class_code)
    if keyword and keyword.strip():
        needle = keyword.strip()
        conditions.append((SysUser.account.contains(needle)) | (SysUser.name.contains(needle)))
    total = (
        await session.execute(select(func.count()).select_from(SysUser).where(*conditions))
    ).scalar_one()
    stmt = (
        select(SysUser)
        .where(*conditions)
        .order_by(SysUser.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars().all()), int(total)


async def find_user_by_account_in_tenant(
    session: AsyncSession, tenant_id: int, account: str
) -> SysUser | None:
    stmt = select(SysUser).where(
        SysUser.tenant_id == tenant_id,
        SysUser.account == account,
        SysUser.deleted == 0,
    )
    return (await session.execute(stmt)).scalars().first()


async def distinct_user_codes(session: AsyncSession, tenant_id: int, column: Any) -> list[str]:
    stmt = (
        select(column)
        .where(
            SysUser.tenant_id == tenant_id,
            SysUser.deleted == 0,
            column.is_not(None),
            column != "",
        )
        .distinct()
        .order_by(column)
    )
    return [str(value) for value in (await session.execute(stmt)).scalars().all()]
