"""身份接入层：登录、当前用户与令牌续期。"""

from __future__ import annotations

from app.core.config import settings
from app.core.deps import Principal, get_principal
from app.core.permissions import list_permissions
from app.core.schemas import ApiResponse
from app.infrastructure.db.session import get_session
from app.modules.identity.models import SysUser
from app.modules.identity.schemas import LoginRequest, TokenOut, UserBrief
from app.modules.identity.service import authenticate, reissue_token, resolve_current_user
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["平台"])


def _brief(user: SysUser) -> UserBrief:
    return UserBrief(
        id=user.id,
        name=user.name,
        role=user.role_code,
        tenant_id=user.tenant_id,
        permissions=list_permissions([user.role_code]),
    )


@router.post(
    "/auth/login",
    response_model=ApiResponse[TokenOut],
    summary="登录",
    description="账号密码登录，返回 Bearer 令牌。一期账号全局唯一。",
)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TokenOut]:
    user, token = await authenticate(session, payload.account, payload.password)
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=TokenOut(
            access_token=token,
            expires_in=settings.access_token_ttl_seconds,
            user=_brief(user),
        ),
    )


@router.get(
    "/auth/me",
    response_model=ApiResponse[UserBrief],
    summary="当前用户",
)
async def me(
    request: Request,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[UserBrief]:
    user = await resolve_current_user(session, principal.tenant_id, principal.user_id)
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=_brief(user),
    )


@router.post(
    "/auth/refresh",
    response_model=ApiResponse[TokenOut],
    summary="刷新令牌",
)
async def refresh(
    request: Request,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TokenOut]:
    user, token = await reissue_token(session, principal.tenant_id, principal.user_id)
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=TokenOut(
            access_token=token,
            expires_in=settings.access_token_ttl_seconds,
            user=_brief(user),
        ),
    )
