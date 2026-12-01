"""R6 LangGraph — 可路由工具定义。

tool_router 根据 intent 决定是否调用工具，返回非空字符串表示工具结果，
空字符串表示让 LLM 自由回答。
"""

from __future__ import annotations

from app.modules.tutor.types import Intent


async def search_questions(tenant_id: int, subject_code: str, grade_code: str, keyword: str) -> str:
    """从题库搜题，返回简洁的题干摘要。"""
    try:
        from app.infrastructure.db.session import SessionFactory
        from app.modules.question.models import Question
        from sqlalchemy import select

        async with SessionFactory() as session:
            stmt = select(Question).where(
                Question.tenant_id == tenant_id,
                Question.subject_code == subject_code,
                Question.grade_code == grade_code,
                Question.lifecycle_status.notin_(["ARCHIVED"]),
            )
            if keyword:
                stmt = stmt.where(Question.stem.ilike(f"%{keyword}%"))
            rows = (await session.execute(stmt.limit(3))).scalars().all()
            if not rows:
                return ""
            parts = []
            for q in rows:
                parts.append(f"· #{q.id}：{(q.stem or '')[:60]}")
            return "题库中找到相关题目：\n" + "\n".join(parts)
    except Exception:  # noqa: S110
        return ""


async def tool_router(intent: Intent | None, text: str, tenant_id: int) -> str:
    """根据 intent 路由到工具；返回空表示不调用工具（让 LLM 直接回答）。"""
    if intent == Intent.SEARCH:
        # 搜题意图：尝试调用题库搜索（轻量工具）
        result = await search_questions(
            tenant_id=tenant_id, subject_code="", grade_code="", keyword=text[:20]
        )
        return result
    # 其他 intent 不触发工具，让 LLM 回答
    return ""
