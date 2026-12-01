"""知识点接入层（扩展接口）：CRUD 与查询。"""

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.question.knowledge_repository import SqlAlchemyKnowledgeRepository
from app.modules.question.knowledge_schemas import (
    KnowledgePointCreate,
    KnowledgePointOut,
    KnowledgePointUpdate,
)
from app.modules.question.knowledge_service import KnowledgeService
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> KnowledgeService:
    return KnowledgeService(SqlAlchemyKnowledgeRepository(session))


@router.get(
    "",
    response_model=ApiResponse[Page[KnowledgePointOut]],
    summary="知识点列表",
)
async def list_knowledge_points(
    subject: str | None = None,
    parent_id: int | None = None,
    keyword: str | None = None,
    root_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("kp:read")),
    service: KnowledgeService = Depends(get_service),
) -> ApiResponse[Page[KnowledgePointOut]]:
    data = await service.list(
        principal.tenant_id,
        subject=subject,
        parent_id=parent_id,
        keyword=keyword,
        root_only=root_only,
        page=page,
        page_size=page_size,
    )
    return ApiResponse(data=data)


@router.post(
    "",
    response_model=ApiResponse[KnowledgePointOut],
    status_code=status.HTTP_201_CREATED,
    summary="新建知识点",
)
async def create_knowledge_point(
    payload: KnowledgePointCreate,
    principal: Principal = Depends(require_permissions("kp:write")),
    service: KnowledgeService = Depends(get_service),
) -> ApiResponse[KnowledgePointOut]:
    return ApiResponse(data=await service.create(principal.tenant_id, payload))


@router.get(
    "/{kp_id}",
    response_model=ApiResponse[KnowledgePointOut],
    summary="知识点详情",
)
async def get_knowledge_point(
    kp_id: int,
    principal: Principal = Depends(require_permissions("kp:read")),
    service: KnowledgeService = Depends(get_service),
) -> ApiResponse[KnowledgePointOut]:
    return ApiResponse(data=await service.get(principal.tenant_id, kp_id))


@router.put(
    "/{kp_id}",
    response_model=ApiResponse[KnowledgePointOut],
    summary="编辑知识点",
)
async def update_knowledge_point(
    kp_id: int,
    payload: KnowledgePointUpdate,
    principal: Principal = Depends(require_permissions("kp:write")),
    service: KnowledgeService = Depends(get_service),
) -> ApiResponse[KnowledgePointOut]:
    data = await service.update(principal.tenant_id, kp_id, payload)
    return ApiResponse(data=data)


@router.delete(
    "/{kp_id}",
    response_model=ApiResponse[None],
    summary="删除知识点",
)
async def delete_knowledge_point(
    kp_id: int,
    principal: Principal = Depends(require_permissions("kp:write")),
    service: KnowledgeService = Depends(get_service),
) -> ApiResponse[None]:
    await service.delete(principal.tenant_id, kp_id)
    return ApiResponse(data=None)
