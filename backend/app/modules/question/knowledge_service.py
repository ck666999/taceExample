"""知识点应用服务：层级、唯一性与引用校验。"""

from __future__ import annotations

from typing import Any

from app.core.errors import AppError, ErrorCode
from app.core.schemas import Page
from app.modules.question.knowledge_repository import KnowledgeRepository
from app.modules.question.knowledge_schemas import (
    KnowledgePointCreate,
    KnowledgePointOut,
    KnowledgePointUpdate,
)
from app.modules.question.models import KnowledgePoint

_MAX_LEVEL = 10


def _to_out(point: KnowledgePoint) -> KnowledgePointOut:
    return KnowledgePointOut(
        id=point.id,
        code=point.code,
        name=point.name,
        subject=point.subject_code,
        parent_id=point.parent_id,
        level=point.level,
        is_atomic=bool(point.is_atomic),
    )


class KnowledgeService:
    def __init__(self, repo: KnowledgeRepository) -> None:
        self._repo = repo

    async def get(self, tenant_id: int, kp_id: int) -> KnowledgePointOut:
        point = await self._repo.get(tenant_id, kp_id)
        if point is None:
            raise AppError(ErrorCode.NOT_FOUND, "知识点不存在")
        return _to_out(point)

    async def list(
        self,
        tenant_id: int,
        *,
        subject: str | None,
        parent_id: int | None,
        keyword: str | None,
        root_only: bool,
        page: int = 1,
        page_size: int = 20,
    ) -> Page[KnowledgePointOut]:
        rows, total = await self._repo.list(
            tenant_id,
            subject=subject,
            parent_id=parent_id,
            keyword=keyword,
            root_only=root_only,
            page=page,
            page_size=page_size,
        )
        return Page(
            items=[_to_out(row) for row in rows],
            page=page,
            page_size=page_size,
            total=total,
        )

    async def _level_for_parent(
        self, tenant_id: int, parent_id: int | None, *, current_id: int | None = None
    ) -> int:
        if parent_id is None:
            return 1
        parent = await self._repo.get(tenant_id, parent_id)
        if parent is None:
            raise AppError(ErrorCode.BAD_REQUEST, "父知识点不存在")
        node = parent
        visited: set[int] = set()
        while node is not None and node.id not in visited:
            if current_id is not None and node.id == current_id:
                raise AppError(ErrorCode.BAD_REQUEST, "父子关系不能成环")
            visited.add(node.id)
            node = (
                await self._repo.get(tenant_id, node.parent_id)
                if node.parent_id is not None
                else None
            )
        level = int(parent.level) + 1
        if level > _MAX_LEVEL:
            raise AppError(ErrorCode.BAD_REQUEST, f"知识点层级不能超过 {_MAX_LEVEL}")
        return level

    async def create(self, tenant_id: int, payload: KnowledgePointCreate) -> KnowledgePointOut:
        code = payload.code.strip().upper()
        if await self._repo.exists_code(tenant_id, code):
            raise AppError(ErrorCode.CONFLICT, "知识点编码已存在")
        level = await self._level_for_parent(tenant_id, payload.parent_id)
        point = await self._repo.create(
            tenant_id,
            {
                "code": code,
                "name": payload.name.strip(),
                "subject": payload.subject.strip().upper(),
                "parent_id": payload.parent_id,
                "level": level,
                "is_atomic": payload.is_atomic,
            },
        )
        await self._repo.commit()
        return _to_out(point)

    async def update(
        self, tenant_id: int, kp_id: int, payload: KnowledgePointUpdate
    ) -> KnowledgePointOut:
        await self.get(tenant_id, kp_id)
        data: dict[str, Any] = {}
        if payload.code is not None:
            code = payload.code.strip().upper()
            if await self._repo.exists_code(tenant_id, code, exclude_id=kp_id):
                raise AppError(ErrorCode.CONFLICT, "知识点编码已存在")
            data["code"] = code
        if payload.name is not None:
            data["name"] = payload.name.strip()
        if payload.subject is not None:
            data["subject"] = payload.subject.strip().upper()
        if "parent_id" in payload.model_fields_set:
            data["level"] = await self._level_for_parent(
                tenant_id, payload.parent_id, current_id=kp_id
            )
            data["parent_id"] = payload.parent_id
        elif payload.level is not None:
            data["level"] = payload.level
        if payload.is_atomic is not None:
            data["is_atomic"] = payload.is_atomic

        updated = await self._repo.update(tenant_id, kp_id, data)
        if updated is None:
            raise AppError(ErrorCode.NOT_FOUND, "知识点不存在")
        await self._repo.commit()
        return _to_out(updated)

    async def delete(self, tenant_id: int, kp_id: int) -> None:
        await self.get(tenant_id, kp_id)
        if await self._repo.child_count(tenant_id, kp_id):
            raise AppError(ErrorCode.CONFLICT, "存在子知识点，不能删除")
        if await self._repo.question_ref_count(tenant_id, kp_id):
            raise AppError(ErrorCode.CONFLICT, "已被题目引用，不能删除")
        await self._repo.soft_delete(tenant_id, kp_id)
        await self._repo.commit()
