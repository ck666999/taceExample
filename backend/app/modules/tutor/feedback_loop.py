"""R9 反馈闭环：点踩→审核→反哺 prompt。

当租户的 NEGATIVE feedback 超过阈值时，自动在系统 prompt 追加一段
"老师反馈的学习重点"，让后续 tutor 对话偏向于纠正性指导。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.infrastructure.db.session import SessionFactory
from app.modules.tutor.models import ChatFeedback
from sqlalchemy import func, select

NEGATIVE_THRESHOLD = 3  # 24h 内 >= 3 条 NEGATIVE → 触发 prompt 注入
REVIEW_WINDOW_HOURS = 24


async def recent_negative_count(tenant_id: int) -> int:
    """近 24h NEGATIVE feedback 计数。"""
    since = datetime.utcnow() - timedelta(hours=REVIEW_WINDOW_HOURS)
    async with SessionFactory() as session:
        result = await session.execute(
            select(func.count(ChatFeedback.id)).where(
                ChatFeedback.tenant_id == tenant_id,
                ChatFeedback.type.in_(["THUMBS_DOWN", "INCORRECT"]),
                ChatFeedback.created_at >= since,
            )
        )
        return result.scalar() or 0


async def recent_negative_comments(tenant_id: int, limit: int = 5) -> list[str]:
    """取近 24h NEGATIVE feedback 的 comment 作为 prompt 片段。"""
    since = datetime.utcnow() - timedelta(hours=REVIEW_WINDOW_HOURS)
    async with SessionFactory() as session:
        rows = (
            (
                await session.execute(
                    select(ChatFeedback.comment)
                    .where(
                        ChatFeedback.tenant_id == tenant_id,
                        ChatFeedback.type.in_(["THUMBS_DOWN", "INCORRECT"]),
                        ChatFeedback.created_at >= since,
                        ChatFeedback.comment.isnot(None),
                    )
                    .order_by(ChatFeedback.created_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return [c.strip() for c in rows if c and len(c.strip()) > 4]


async def build_prompt_addendum(tenant_id: int) -> str:
    """若触发阈值，返回注入系统 prompt 的片段；否则空串。"""
    count = await recent_negative_count(tenant_id)
    if count < NEGATIVE_THRESHOLD:
        return ""
    comments = await recent_negative_comments(tenant_id)
    if not comments:
        return ""
    # 去重 + 截断
    uniq: list[str] = []
    for c in comments:
        if c not in uniq:
            uniq.append(c)
        if len(uniq) >= 3:
            break
    header = f"[近期用户反馈的学习重点（{count} 条）]"
    body = "\n".join(f"- {c}" for c in uniq)
    return f"\n\n{header}\n{body}\n请在本轮对话中特别关注以上问题，耐心纠正。"
