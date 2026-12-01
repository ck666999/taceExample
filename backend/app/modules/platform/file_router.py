"""文件接入层：上传与鉴权下载。"""

from __future__ import annotations

from urllib.parse import quote

from app.core.deps import Principal, get_principal, require_permissions, require_roles
from app.core.errors import AppError, ErrorCode
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.identity.models import SysFile
from app.modules.platform import file_service
from app.modules.platform.schemas import FileItem, FileRef
from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/files", tags=["文件"])


def _item(record: SysFile) -> FileItem:
    return FileItem(
        file_id=record.id,
        name=record.name,
        size=record.size_bytes,
        content_type=record.content_type or "application/octet-stream",
        url=f"/api/v1/files/{record.id}/download",
        biz_type=record.biz_type,
        uploaded_by=record.uploaded_by,
        created_at=record.created_at,
    )


@router.get("", response_model=ApiResponse[Page[FileItem]], summary="文件列表")
async def list_files(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    biz_type: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    principal: Principal = Depends(require_permissions("file:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[Page[FileItem]]:
    items, total = await file_service.list_files(
        session,
        tenant_id=principal.tenant_id,
        page=page,
        page_size=page_size,
        biz_type=biz_type,
        keyword=keyword,
    )
    return ApiResponse(
        data=Page(
            items=[_item(item) for item in items],
            page=page,
            page_size=page_size,
            total=total,
        )
    )


@router.get("/{file_id}", response_model=ApiResponse[FileItem], summary="文件详情")
async def get_file(
    file_id: int,
    principal: Principal = Depends(require_permissions("file:read")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[FileItem]:
    record = await file_service.get_file(session, principal.tenant_id, file_id)
    return ApiResponse(data=_item(record))


@router.delete("/{file_id}", status_code=204, response_class=Response, summary="删除文件")
async def delete_file(
    file_id: int,
    principal: Principal = Depends(require_roles("TEACHER", "ADMIN")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await file_service.delete_file(session, principal.tenant_id, file_id)
    return Response(status_code=204)


@router.post(
    "",
    response_model=ApiResponse[FileRef],
    status_code=201,
    summary="上传文件",
)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    biz_type: str = Form(default="OTHER"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[FileRef]:
    data = await file.read()
    record = await file_service.save_upload(
        session,
        tenant_id=principal.tenant_id,
        uploaded_by=principal.user_id,
        filename=file.filename or "unnamed",
        content_type=file.content_type,
        data=data,
        biz_type=biz_type,
    )
    return ApiResponse(
        trace_id=getattr(request.state, "trace_id", "-"),
        data=FileRef(
            file_id=record.id,
            name=record.name,
            size=record.size_bytes,
            content_type=record.content_type or "application/octet-stream",
            url=f"/api/v1/files/{record.id}/download",
        ),
    )


@router.get("/{file_id}/download", summary="下载文件")
async def download_file(
    file_id: int,
    principal: Principal = Depends(require_permissions("file:read")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    record, data = await file_service.get_download(session, principal.tenant_id, file_id)
    if data is None:
        raise AppError(ErrorCode.NOT_FOUND, "文件不可用")
    filename = quote(record.name)
    return Response(
        content=data,
        media_type=record.content_type or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
