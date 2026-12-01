"""通知接入层：教师发布，学生阅读。"""

from __future__ import annotations

from app.core.deps import Principal, require_permissions, require_roles
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.notice import service
from app.modules.notice.schemas import (
    NoticeCreate,
    NoticeOut,
    NoticeUpdate,
    UnreadCount,
)
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/notices", tags=["通知"])


@router.get("", response_model=ApiResponse[Page[NoticeOut]], summary="通知列表")
async def list_notices(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(require_permissions("notice:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[Page[NoticeOut]]:
    data = await service.list_notices(
        session,
        principal,
        page=page,
        page_size=page_size,
        status=status_,
    )
    return ApiResponse(data=data)


@router.get(
    "/unread-count",
    response_model=ApiResponse[UnreadCount],
    summary="未读通知数",
)
async def unread_count(
    principal: Principal = Depends(require_permissions("notice:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[UnreadCount]:
    return ApiResponse(data=await service.unread_count(session, principal))


@router.get(
    "/{notice_id}",
    response_model=ApiResponse[NoticeOut],
    summary="通知详情",
)
async def get_notice(
    notice_id: int,
    principal: Principal = Depends(require_permissions("notice:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[NoticeOut]:
    return ApiResponse(data=await service.get_notice(session, principal, notice_id))


@router.post(
    "",
    response_model=ApiResponse[NoticeOut],
    status_code=status.HTTP_201_CREATED,
    summary="发布通知",
)
async def create_notice(
    payload: NoticeCreate,
    principal: Principal = Depends(require_roles("TEACHER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[NoticeOut]:
    return ApiResponse(data=await service.create_notice(session, principal, payload))


@router.put(
    "/{notice_id}",
    response_model=ApiResponse[NoticeOut],
    summary="编辑通知",
)
async def update_notice(
    notice_id: int,
    payload: NoticeUpdate,
    principal: Principal = Depends(require_roles("TEACHER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[NoticeOut]:
    return ApiResponse(data=await service.update_notice(session, principal, notice_id, payload))


@router.post(
    "/{notice_id}/withdraw",
    response_model=ApiResponse[NoticeOut],
    summary="撤回通知",
)
async def withdraw_notice(
    notice_id: int,
    principal: Principal = Depends(require_roles("TEACHER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[NoticeOut]:
    return ApiResponse(data=await service.withdraw_notice(session, principal, notice_id))


@router.post(
    "/{notice_id}/read",
    response_model=ApiResponse[UnreadCount],
    summary="标记已读",
)
async def mark_read(
    notice_id: int,
    principal: Principal = Depends(require_permissions("notice:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[UnreadCount]:
    return ApiResponse(data=await service.mark_read(session, principal, notice_id))
