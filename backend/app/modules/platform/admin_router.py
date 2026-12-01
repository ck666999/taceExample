"""管理端指标接入层：仅 ADMIN 可查看。"""

from __future__ import annotations

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse
from app.infrastructure.db.session import get_session
from app.modules.platform import metrics_service
from app.modules.platform.schemas import Metrics
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/admin/metrics", tags=["管理"])


@router.get(
    "/overview",
    response_model=ApiResponse[Metrics],
    summary="指标总览",
)
async def metrics_overview(
    principal: Principal = Depends(require_permissions("admin:metrics")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[Metrics]:
    data = await metrics_service.overview(session, principal.tenant_id)
    return ApiResponse(data=data)
