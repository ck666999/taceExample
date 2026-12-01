"""任务中心接入层：列表、详情、重试。"""

from __future__ import annotations

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page, TaskRef
from app.infrastructure.db.session import get_session
from app.modules.platform import task_service
from app.modules.platform.schemas import TaskOut
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/tasks", tags=["任务"])


@router.get("", response_model=ApiResponse[Page[TaskOut]], summary="分页查询异步任务")
async def list_tasks(
    request: Request,
    status: str | None = Query(default=None),
    biz_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("task:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[Page[TaskOut]]:
    items, total = await task_service.list_tasks(
        session,
        tenant_id=principal.tenant_id,
        status=status,
        biz_type=biz_type,
        page=page,
        page_size=page_size,
    )
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=Page(
            items=[TaskOut.model_validate(item) for item in items],
            page=page,
            page_size=page_size,
            total=total,
        ),
    )


@router.get("/{task_id}", response_model=ApiResponse[TaskOut], summary="任务详情")
async def get_task(
    task_id: int,
    request: Request,
    principal: Principal = Depends(require_permissions("task:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TaskOut]:
    task = await task_service.get_task(session, principal.tenant_id, task_id)
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=TaskOut.model_validate(task),
    )


@router.post("/{task_id}/retry", response_model=ApiResponse[TaskRef], summary="重试失败任务")
async def retry_task(
    task_id: int,
    request: Request,
    principal: Principal = Depends(require_permissions("task:retry")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TaskRef]:
    task = await task_service.retry_task(session, principal.tenant_id, task_id)
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=TaskRef(task_id=task.id, status=task.status),
    )
