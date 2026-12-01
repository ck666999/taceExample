"""文件用例：校验、落存储、写元数据、下载寻址。"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.modules.identity.models import SysFile
from app.modules.platform.storage import get_storage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

ALLOWED_EXTENSIONS = {"pdf", "docx", "xlsx", "png", "jpg", "jpeg", "csv"}
ALLOWED_BIZ_TYPES = {"LESSON_PLAN", "IMPORT", "OTHER"}


def _extension(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


async def save_upload(
    session: AsyncSession,
    *,
    tenant_id: int,
    uploaded_by: int | None,
    filename: str,
    content_type: str | None,
    data: bytes,
    biz_type: str = "OTHER",
) -> SysFile:
    if biz_type not in ALLOWED_BIZ_TYPES:
        raise AppError(ErrorCode.BAD_REQUEST, "不支持的业务类型")
    extension = _extension(filename)
    if extension not in ALLOWED_EXTENSIONS:
        raise AppError(ErrorCode.BAD_REQUEST, "不支持的文件类型")
    if len(data) == 0:
        raise AppError(ErrorCode.BAD_REQUEST, "文件内容为空")
    if len(data) > settings.max_upload_bytes:
        raise AppError(ErrorCode.BAD_REQUEST, "文件超过大小上限")

    digest = hashlib.sha256(data).hexdigest()
    object_key = f"{tenant_id}/{datetime.now():%Y%m}/{uuid4().hex}.{extension}"
    await get_storage().put(object_key, data, content_type or "application/octet-stream")

    record = SysFile(
        tenant_id=tenant_id,
        biz_type=biz_type,
        object_key=object_key,
        name=filename,
        content_type=content_type,
        size_bytes=len(data),
        sha256=digest,
        uploaded_by=uploaded_by,
        status=1,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


async def get_download(
    session: AsyncSession, tenant_id: int, file_id: int
) -> tuple[SysFile, bytes | None]:
    stmt = select(SysFile).where(
        SysFile.id == file_id,
        SysFile.tenant_id == tenant_id,
        SysFile.deleted == 0,
        SysFile.status == 1,
    )
    record = (await session.execute(stmt)).scalars().first()
    if record is None:
        raise AppError(ErrorCode.NOT_FOUND, "文件不存在")

    data = await get_storage().read(record.object_key)
    return record, data


def _conditions(tenant_id: int) -> list:
    return [
        SysFile.tenant_id == tenant_id,
        SysFile.deleted == 0,
        SysFile.status == 1,
    ]


async def list_files(
    session: AsyncSession,
    *,
    tenant_id: int,
    page: int,
    page_size: int,
    biz_type: str | None = None,
    keyword: str | None = None,
) -> tuple[list[SysFile], int]:
    conditions = _conditions(tenant_id)
    if biz_type:
        conditions.append(SysFile.biz_type == biz_type)
    if keyword and keyword.strip():
        conditions.append(SysFile.name.contains(keyword.strip()))

    total = (
        await session.execute(select(func.count()).select_from(SysFile).where(*conditions))
    ).scalar_one()
    stmt = (
        select(SysFile)
        .where(*conditions)
        .order_by(SysFile.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list((await session.execute(stmt)).scalars().all())
    return items, int(total)


async def get_file(session: AsyncSession, tenant_id: int, file_id: int) -> SysFile:
    stmt = select(SysFile).where(SysFile.id == file_id, *_conditions(tenant_id))
    record = (await session.execute(stmt)).scalars().first()
    if record is None:
        raise AppError(ErrorCode.NOT_FOUND, "文件不存在")
    return record


async def delete_file(session: AsyncSession, tenant_id: int, file_id: int) -> None:
    record = await get_file(session, tenant_id, file_id)
    record.deleted = 1
    await session.commit()
