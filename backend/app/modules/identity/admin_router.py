"""系统管理接入层：仅 ADMIN 可维护租户用户。"""

from __future__ import annotations

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.identity import admin_service
from app.modules.identity.schemas import (
    AdminUserCreate,
    AdminUserOut,
    AdminUserUpdate,
    ResetPasswordRequest,
    UserOptions,
)
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/admin/users", tags=["管理"])


@router.get(
    "/options",
    response_model=ApiResponse[UserOptions],
    summary="用户管理选项",
)
async def user_options(
    principal: Principal = Depends(require_permissions("admin:user")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[UserOptions]:
    return ApiResponse(data=await admin_service.options(session, principal.tenant_id))


@router.get(
    "",
    response_model=ApiResponse[Page[AdminUserOut]],
    summary="用户列表",
)
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    role: str | None = Query(default=None),
    status_: int | None = Query(default=None, alias="status", ge=0, le=1),
    keyword: str | None = Query(default=None),
    class_code: str | None = Query(default=None),
    principal: Principal = Depends(require_permissions("admin:user")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[Page[AdminUserOut]]:
    data = await admin_service.list_users(
        session,
        principal.tenant_id,
        page=page,
        page_size=page_size,
        role=role,
        status=status_,
        keyword=keyword,
        class_code=class_code,
    )
    return ApiResponse(data=data)


@router.post(
    "",
    response_model=ApiResponse[AdminUserOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建用户",
)
async def create_user(
    payload: AdminUserCreate,
    principal: Principal = Depends(require_permissions("admin:user")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[AdminUserOut]:
    data = await admin_service.create_user(session, principal.tenant_id, payload)
    return ApiResponse(data=data)


@router.put(
    "/{user_id}",
    response_model=ApiResponse[AdminUserOut],
    summary="更新用户",
)
async def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    principal: Principal = Depends(require_permissions("admin:user")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[AdminUserOut]:
    data = await admin_service.update_user(
        session, principal.tenant_id, user_id, payload, principal.user_id
    )
    return ApiResponse(data=data)


@router.post(
    "/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="重置密码",
)
async def reset_password(
    user_id: int,
    payload: ResetPasswordRequest,
    principal: Principal = Depends(require_permissions("admin:user")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await admin_service.reset_password(session, principal.tenant_id, user_id, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
