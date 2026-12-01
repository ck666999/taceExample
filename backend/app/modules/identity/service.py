"""登录用例：校验凭证、签发令牌、更新最近登录时间。"""

from __future__ import annotations

import asyncio

from app.core.errors import AppError, ErrorCode
from app.core.security import create_access_token, verify_password
from app.modules.identity.models import SysUser
from app.modules.identity.repository import (
    find_user_by_account,
    find_user_by_id,
    touch_last_login,
)
from sqlalchemy.ext.asyncio import AsyncSession


async def authenticate(session: AsyncSession, account: str, password: str) -> tuple[SysUser, str]:
    user = await find_user_by_account(session, account)
    # 不区分「账号不存在」与「密码错误」，避免账号探测
    if user is None or user.status != 1:
        raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")
    # bcrypt 为 CPU 密集操作，放入线程池避免阻塞事件循环
    if not await asyncio.to_thread(verify_password, password, user.password_hash):
        raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")

    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id, roles=(user.role_code,))

    try:
        await touch_last_login(session, user)
    except Exception:
        # 最近登录时间不影响登录结果，失败时回滚但继续返回令牌
        await session.rollback()

    return user, token


async def resolve_current_user(session: AsyncSession, tenant_id: int, user_id: int) -> SysUser:
    user = await find_user_by_id(session, tenant_id, user_id)
    if user is None or user.status != 1:
        raise AppError(ErrorCode.UNAUTHORIZED, "登录已失效，请重新登录")
    return user


async def reissue_token(session: AsyncSession, tenant_id: int, user_id: int) -> tuple[SysUser, str]:
    user = await resolve_current_user(session, tenant_id, user_id)
    token = create_access_token(user_id=user.id, tenant_id=user.tenant_id, roles=(user.role_code,))
    return user, token
