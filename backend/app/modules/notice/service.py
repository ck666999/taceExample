"""通知应用服务：范围校验、发布/撤回、学生可见性与已读。"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.deps import Principal
from app.core.errors import AppError, ErrorCode
from app.core.schemas import Page
from app.modules.identity.models import SysUser
from app.modules.notice import repository
from app.modules.notice.models import Notice
from app.modules.notice.schemas import (
    NoticeCreate,
    NoticeOut,
    NoticeUpdate,
    UnreadCount,
)
from sqlalchemy.ext.asyncio import AsyncSession


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _is_student(principal: Principal) -> bool:
    return "STUDENT" in principal.roles and not ({"TEACHER", "ADMIN"} & set(principal.roles))


async def _student_of(session: AsyncSession, principal: Principal) -> SysUser | None:
    if not _is_student(principal):
        return None
    student = await repository.get_user(session, principal.tenant_id, principal.user_id)
    if student is None:
        raise AppError(ErrorCode.UNAUTHORIZED, "登录已失效，请重新登录")
    return student


def _validate_scope(scope: str, grade_code: str | None, class_code: str | None) -> None:
    if scope == "GRADE" and not grade_code:
        raise AppError(ErrorCode.BAD_REQUEST, "年级通知必须指定年级")
    if scope == "CLASS" and not class_code:
        raise AppError(ErrorCode.BAD_REQUEST, "班级通知必须指定班级")


def _out(
    notice: Notice,
    *,
    publisher_name: str | None = None,
    is_read: bool = False,
    read_count: int = 0,
) -> NoticeOut:
    return NoticeOut(
        id=notice.id,
        title=notice.title,
        content=notice.content,
        scope=notice.scope,
        grade_code=notice.grade_code,
        class_code=notice.class_code,
        status=notice.status,
        publisher_id=notice.publisher_id,
        publisher_name=publisher_name,
        published_at=notice.published_at,
        created_at=notice.created_at,
        is_read=is_read,
        read_count=read_count,
    )


async def list_notices(
    session: AsyncSession,
    principal: Principal,
    *,
    page: int,
    page_size: int,
    status: str | None = None,
) -> Page[NoticeOut]:
    student = await _student_of(session, principal)
    notices, total = await repository.list_notices(
        session,
        principal.tenant_id,
        page=page,
        page_size=page_size,
        status=status,
        student=student,
    )
    notice_ids = [notice.id for notice in notices]
    names = await repository.publisher_names(
        session, principal.tenant_id, [notice.publisher_id for notice in notices]
    )
    if student is not None:
        read = await repository.read_ids(session, principal.tenant_id, student.id, notice_ids)
        counts: dict[int, int] = {}
    else:
        read = set()
        counts = await repository.read_counts(session, principal.tenant_id, notice_ids)
    return Page(
        list=[
            _out(
                notice,
                publisher_name=names.get(notice.publisher_id),
                is_read=notice.id in read,
                read_count=counts.get(notice.id, 0),
            )
            for notice in notices
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


async def get_notice(session: AsyncSession, principal: Principal, notice_id: int) -> NoticeOut:
    student = await _student_of(session, principal)
    notice = await repository.get_notice(session, principal.tenant_id, notice_id, student=student)
    if notice is None:
        raise AppError(ErrorCode.NOT_FOUND, "通知不存在")
    names = await repository.publisher_names(session, principal.tenant_id, [notice.publisher_id])
    is_read = False
    read_count = 0
    if student is not None:
        is_read = (
            await repository.find_read(session, principal.tenant_id, notice.id, student.id)
            is not None
        )
    else:
        read_count = (await repository.read_counts(session, principal.tenant_id, [notice.id])).get(
            notice.id, 0
        )
    return _out(
        notice,
        publisher_name=names.get(notice.publisher_id),
        is_read=is_read,
        read_count=read_count,
    )


async def create_notice(
    session: AsyncSession, principal: Principal, payload: NoticeCreate
) -> NoticeOut:
    scope = payload.scope
    grade_code = (payload.grade_code or "").strip() or None
    class_code = (payload.class_code or "").strip() or None
    _validate_scope(scope, grade_code, class_code)
    notice = Notice(
        tenant_id=principal.tenant_id,
        title=payload.title.strip(),
        content=payload.content.strip(),
        scope=scope,
        grade_code=grade_code,
        class_code=class_code,
        status="PUBLISHED",
        publisher_id=principal.user_id,
        published_at=_now(),
    )
    session.add(notice)
    await session.commit()
    await session.refresh(notice)
    return _out(notice, publisher_name=None)


async def _require_published_notice(
    session: AsyncSession, tenant_id: int, notice_id: int
) -> Notice:
    notice = await repository.get_notice(session, tenant_id, notice_id)
    if notice is None:
        raise AppError(ErrorCode.NOT_FOUND, "通知不存在")
    return notice


def _require_owner(notice: Notice, principal: Principal) -> None:
    if "ADMIN" not in principal.roles and notice.publisher_id != principal.user_id:
        raise AppError(ErrorCode.FORBIDDEN, "只能操作自己发布的通知")


async def update_notice(
    session: AsyncSession,
    principal: Principal,
    notice_id: int,
    payload: NoticeUpdate,
) -> NoticeOut:
    notice = await _require_published_notice(session, principal.tenant_id, notice_id)
    _require_owner(notice, principal)
    changes = payload.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        notice.title = changes["title"].strip()
    if "content" in changes and changes["content"] is not None:
        notice.content = changes["content"].strip()
    if "scope" in changes and changes["scope"] is not None:
        notice.scope = changes["scope"]
    if "grade_code" in changes:
        notice.grade_code = (changes["grade_code"] or "").strip() or None
    if "class_code" in changes:
        notice.class_code = (changes["class_code"] or "").strip() or None
    _validate_scope(notice.scope, notice.grade_code, notice.class_code)
    await session.commit()
    await session.refresh(notice)
    names = await repository.publisher_names(session, principal.tenant_id, [notice.publisher_id])
    return _out(notice, publisher_name=names.get(notice.publisher_id))


async def withdraw_notice(session: AsyncSession, principal: Principal, notice_id: int) -> NoticeOut:
    notice = await _require_published_notice(session, principal.tenant_id, notice_id)
    _require_owner(notice, principal)
    notice.status = "WITHDRAWN"
    await session.commit()
    await session.refresh(notice)
    names = await repository.publisher_names(session, principal.tenant_id, [notice.publisher_id])
    return _out(notice, publisher_name=names.get(notice.publisher_id))


async def mark_read(session: AsyncSession, principal: Principal, notice_id: int) -> UnreadCount:
    student = await _student_of(session, principal)
    if student is None:
        raise AppError(ErrorCode.FORBIDDEN, "仅学生可标记通知已读")
    notice = await repository.get_notice(session, principal.tenant_id, notice_id, student=student)
    if notice is None:
        raise AppError(ErrorCode.NOT_FOUND, "通知不存在")
    existing = await repository.find_read(session, principal.tenant_id, notice_id, student.id)
    if existing is None:
        await repository.add_read(session, principal.tenant_id, notice_id, student.id)
        await session.commit()
    return UnreadCount(count=await repository.unread_count(session, principal.tenant_id, student))


async def unread_count(session: AsyncSession, principal: Principal) -> UnreadCount:
    student = await _student_of(session, principal)
    if student is None:
        return UnreadCount(count=0)
    return UnreadCount(count=await repository.unread_count(session, principal.tenant_id, student))
