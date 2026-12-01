"""R10 多租户管理：SysTenant CRUD + 配额调整。仅 ADMIN 可操作。"""

from __future__ import annotations

from app.core.deps import Principal, require_permissions
from app.core.errors import AppError, ErrorCode
from app.core.schemas import ApiResponse
from app.infrastructure.db.session import get_session
from app.modules.identity.models import SysTenant
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/admin/tenants", tags=["管理-多租户"])


class TenantIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=128)
    stage: str | None = None
    ai_token_daily_limit: int = Field(default=200_000, ge=10_000, le=2_000_000)


class TenantOut(BaseModel):
    id: int
    code: str
    name: str
    stage: str | None
    status: int
    ai_token_daily_limit: int

    class Config:
        from_attributes = True


@router.get("", response_model=ApiResponse[list[TenantOut]], summary="租户列表")
async def list_tenants(
    principal: Principal = Depends(require_permissions("admin:tenant")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[list[TenantOut]]:
    rows = (await session.execute(select(SysTenant).order_by(SysTenant.id))).scalars().all()
    return ApiResponse(data=list(rows))


@router.post("", response_model=ApiResponse[TenantOut], summary="创建租户")
async def create_tenant(
    payload: TenantIn,
    principal: Principal = Depends(require_permissions("admin:tenant")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TenantOut]:
    existing = (
        await session.execute(select(SysTenant).where(SysTenant.code == payload.code))
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(ErrorCode.CONFLICT, f"租户 code={payload.code} 已存在")
    t = SysTenant(
        code=payload.code,
        name=payload.name,
        stage=payload.stage,
        status=1,
        ai_token_daily_limit=payload.ai_token_daily_limit,
    )
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return ApiResponse(data=t)


@router.patch("/{tenant_id}/quota", response_model=ApiResponse[TenantOut], summary="调整配额")
async def update_quota(
    tenant_id: int,
    ai_token_daily_limit: int = 200_000,
    principal: Principal = Depends(require_permissions("admin:tenant")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TenantOut]:
    t = (
        await session.execute(select(SysTenant).where(SysTenant.id == tenant_id))
    ).scalar_one_or_none()
    if t is None:
        raise AppError(ErrorCode.NOT_FOUND, "租户不存在")
    t.ai_token_daily_limit = ai_token_daily_limit
    await session.commit()
    await session.refresh(t)
    return ApiResponse(data=t)
