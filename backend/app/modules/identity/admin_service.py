"""系统管理应用服务：租户内用户维护与基础选项。"""

from __future__ import annotations

from app.core.errors import AppError, ErrorCode
from app.core.schemas import Page
from app.core.security import hash_password
from app.modules.identity import repository
from app.modules.identity.models import SysUser
from app.modules.identity.schemas import (
    AdminUserCreate,
    AdminUserOut,
    AdminUserUpdate,
    ResetPasswordRequest,
    UserOptions,
)
from sqlalchemy.ext.asyncio import AsyncSession


def _out(user: SysUser) -> AdminUserOut:
    return AdminUserOut(
        id=user.id,
        account=user.account,
        name=user.name,
        role=user.role_code,
        grade_code=user.grade_code,
        class_code=user.class_code,
        status=user.status,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


async def _require_user(session: AsyncSession, tenant_id: int, user_id: int) -> SysUser:
    user = await repository.find_user_by_id(session, tenant_id, user_id)
    if user is None:
        raise AppError(ErrorCode.NOT_FOUND, "用户不存在")
    return user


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
) -> Page[AdminUserOut]:
    users, total = await repository.list_users(
        session,
        tenant_id,
        page=page,
        page_size=page_size,
        role=role,
        status=status,
        keyword=keyword,
        class_code=class_code,
    )
    return Page(
        list=[_out(user) for user in users],
        page=page,
        page_size=page_size,
        total=total,
    )


async def create_user(
    session: AsyncSession, tenant_id: int, payload: AdminUserCreate
) -> AdminUserOut:
    account = payload.account.strip()
    existing = await repository.find_user_by_account_in_tenant(session, tenant_id, account)
    if existing is not None:
        raise AppError(ErrorCode.CONFLICT, "账号已存在")
    user = SysUser(
        tenant_id=tenant_id,
        account=account,
        password_hash=hash_password(payload.password),
        name=payload.name.strip(),
        role_code=payload.role,
        grade_code=(payload.grade_code or "").strip() or None,
        class_code=(payload.class_code or "").strip() or None,
        status=payload.status,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return _out(user)


async def update_user(
    session: AsyncSession,
    tenant_id: int,
    user_id: int,
    payload: AdminUserUpdate,
    operator_id: int,
) -> AdminUserOut:
    user = await _require_user(session, tenant_id, user_id)
    if payload.status == 0 and user.id == operator_id:
        raise AppError(ErrorCode.CONFLICT, "不能禁用当前登录账号")
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.role is not None:
        user.role_code = payload.role
    if payload.grade_code is not None:
        user.grade_code = payload.grade_code.strip() or None
    if payload.class_code is not None:
        user.class_code = payload.class_code.strip() or None
    if payload.status is not None:
        user.status = payload.status
    await session.commit()
    await session.refresh(user)
    return _out(user)


async def reset_password(
    session: AsyncSession,
    tenant_id: int,
    user_id: int,
    payload: ResetPasswordRequest,
) -> None:
    user = await _require_user(session, tenant_id, user_id)
    user.password_hash = hash_password(payload.password)
    await session.commit()


async def options(session: AsyncSession, tenant_id: int) -> UserOptions:
    grades = await repository.distinct_user_codes(session, tenant_id, SysUser.grade_code)
    classes = await repository.distinct_user_codes(session, tenant_id, SysUser.class_code)
    return UserOptions(
        roles=["ADMIN", "TEACHER", "STUDENT"],
        grades=grades,
        classes=classes,
    )
