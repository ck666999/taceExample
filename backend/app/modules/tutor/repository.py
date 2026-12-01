"""智教小E 仓储：会话、消息、反馈、引用与日报聚合，全部带租户过滤。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from app.modules.exam.models import AnswerRecord
from app.modules.memory.models import MemoryUnit
from app.modules.platform.models import AuditLog
from app.modules.question.models import KnowledgePoint, Question, QuestionKnowledge
from app.modules.tutor.models import ChatFeedback, Conversation, Message
from sqlalchemy import and_, case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession


class TutorRepository(Protocol):
    async def get_conversation(
        self, tenant_id: int, user_id: int, conversation_id: int
    ) -> Conversation | None: ...

    async def list_conversations(
        self, tenant_id: int, user_id: int, *, page: int, page_size: int
    ) -> tuple[list[Conversation], int]: ...

    async def create_conversation(
        self, tenant_id: int, *, user_id: int, title: str, intent: str, now: datetime
    ) -> Conversation: ...

    async def add_message(
        self,
        tenant_id: int,
        *,
        conversation_id: int,
        role: str,
        content: str,
        intent: str | None = None,
        citations: list[dict[str, Any]] | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: int = 0,
        blocked: int = 0,
        trace_id: str | None = None,
    ) -> Message: ...

    async def get_owned_message(
        self, tenant_id: int, user_id: int, message_id: int
    ) -> Message | None: ...

    async def list_messages(
        self,
        tenant_id: int,
        user_id: int,
        conversation_id: int,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[Message], int]: ...

    async def recent_history(
        self, tenant_id: int, conversation_id: int, limit: int = 6
    ) -> list[dict[str, str]]: ...

    async def search_knowledge(
        self, tenant_id: int, *, subject: str | None, keyword: str | None, limit: int = 3
    ) -> list[KnowledgePoint]: ...

    async def latest_question(
        self, tenant_id: int, *, subject: str | None, grade: str | None
    ) -> Question | None: ...

    async def practice_stats(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> tuple[int, int, int]: ...

    async def weak_points(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime, limit: int = 3
    ) -> list[str]: ...

    async def latest_mood(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> str | None: ...

    async def user_message_count(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> int: ...

    async def add_feedback(
        self,
        tenant_id: int,
        *,
        message_id: int,
        user_id: int,
        type_: str,
        comment: str | None,
        correction: str | None,
    ) -> ChatFeedback: ...

    async def list_feedbacks(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> tuple[list[Any], int]: ...

    async def get_feedback(self, tenant_id: int, feedback_id: int) -> ChatFeedback | None: ...

    async def mark_feedback_processed(self, tenant_id: int, feedback_id: int) -> None: ...

    async def add_audit(
        self,
        tenant_id: int,
        *,
        user_id: int | None,
        action: str,
        detail: dict[str, Any],
        trace_id: str | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...


class SqlAlchemyTutorRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_conversation(
        self, tenant_id: int, user_id: int, conversation_id: int
    ) -> Conversation | None:
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_id,
            Conversation.deleted == 0,
            Conversation.status == 1,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_conversations(
        self, tenant_id: int, user_id: int, *, page: int, page_size: int
    ) -> tuple[list[Conversation], int]:
        conditions = [
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_id,
            Conversation.deleted == 0,
            Conversation.status == 1,
        ]
        total = (
            await self._session.execute(
                select(func.count()).select_from(Conversation).where(*conditions)
            )
        ).scalar_one()
        rows = (
            (
                await self._session.execute(
                    select(Conversation)
                    .where(*conditions)
                    .order_by(Conversation.last_message_at.desc(), Conversation.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return list(rows), int(total)

    async def create_conversation(
        self, tenant_id: int, *, user_id: int, title: str, intent: str, now: datetime
    ) -> Conversation:
        conversation = Conversation(
            tenant_id=tenant_id,
            user_id=user_id,
            title=title,
            last_intent=intent,
            message_count=0,
            last_message_at=now,
            status=1,
        )
        self._session.add(conversation)
        await self._session.flush()
        await self._session.refresh(conversation)
        return conversation

    async def add_message(
        self,
        tenant_id: int,
        *,
        conversation_id: int,
        role: str,
        content: str,
        intent: str | None = None,
        citations: list[dict[str, Any]] | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: int = 0,
        blocked: int = 0,
        trace_id: str | None = None,
    ) -> Message:
        message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            intent=intent,
            citations_json=citations,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            blocked=blocked,
            trace_id=trace_id,
        )
        self._session.add(message)
        await self._session.flush()
        await self._session.refresh(message)
        return message

    async def get_owned_message(
        self, tenant_id: int, user_id: int, message_id: int
    ) -> Message | None:
        stmt = (
            select(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.id == message_id,
                Message.tenant_id == tenant_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.deleted == 0,
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_messages(
        self,
        tenant_id: int,
        user_id: int,
        conversation_id: int,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[Message], int]:
        conditions = [
            Message.tenant_id == tenant_id,
            Message.conversation_id == conversation_id,
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_id,
            Conversation.deleted == 0,
        ]
        total = (
            await self._session.execute(
                select(func.count())
                .select_from(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(*conditions)
            )
        ).scalar_one()
        rows = (
            (
                await self._session.execute(
                    select(Message)
                    .join(Conversation, Conversation.id == Message.conversation_id)
                    .where(*conditions)
                    .order_by(Message.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return list(rows), int(total)

    async def recent_history(
        self, tenant_id: int, conversation_id: int, limit: int = 6
    ) -> list[dict[str, str]]:
        rows = (
            (
                await self._session.execute(
                    select(Message)
                    .where(
                        Message.tenant_id == tenant_id,
                        Message.conversation_id == conversation_id,
                        Message.blocked == 0,
                    )
                    .order_by(Message.id.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return [
            {"role": row.role, "content": row.content}
            for row in reversed(rows)
            if row.role in {"user", "assistant"}
        ]

    async def search_knowledge(
        self, tenant_id: int, *, subject: str | None, keyword: str | None, limit: int = 3
    ) -> list[KnowledgePoint]:
        stmt = select(KnowledgePoint).where(
            KnowledgePoint.tenant_id == tenant_id,
            KnowledgePoint.deleted == 0,
        )
        if subject:
            stmt = stmt.where(KnowledgePoint.subject_code == subject)
        if keyword:
            stmt = stmt.where(KnowledgePoint.name.contains(keyword[:20]))
        rows = (
            (
                await self._session.execute(
                    stmt.order_by(KnowledgePoint.level, KnowledgePoint.code).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return list(rows)

    async def latest_question(
        self, tenant_id: int, *, subject: str | None, grade: str | None
    ) -> Question | None:
        stmt = select(Question).where(
            Question.tenant_id == tenant_id,
            Question.deleted == 0,
            Question.lifecycle_status.in_(["PUBLISHED", "DRAFT"]),
        )
        if subject:
            stmt = stmt.where(Question.subject_code == subject)
        if grade:
            stmt = stmt.where(Question.grade_code == grade)
        return (
            await self._session.execute(stmt.order_by(Question.id.desc()).limit(1))
        ).scalar_one_or_none()

    async def practice_stats(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> tuple[int, int, int]:
        """返回 (练习总数, 判定正确数, 已判定数)。"""
        stmt = select(
            func.count(),
            func.sum(case((AnswerRecord.is_correct == 1, 1), else_=0)),
            func.count(AnswerRecord.is_correct),
        ).where(
            AnswerRecord.tenant_id == tenant_id,
            AnswerRecord.student_id == user_id,
            AnswerRecord.deleted == 0,
            AnswerRecord.created_at >= start,
            AnswerRecord.created_at < end,
        )
        total, correct, graded = (await self._session.execute(stmt)).one()
        return int(total or 0), int(correct or 0), int(graded or 0)

    async def weak_points(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime, limit: int = 3
    ) -> list[str]:
        stmt = (
            select(KnowledgePoint.name, func.count().label("wrong"))
            .join(QuestionKnowledge, QuestionKnowledge.kp_id == KnowledgePoint.id)
            .join(AnswerRecord, AnswerRecord.question_id == QuestionKnowledge.question_id)
            .join(
                Question,
                and_(
                    Question.id == AnswerRecord.question_id,
                    Question.tenant_id == tenant_id,
                    Question.deleted == 0,
                ),
            )
            .where(
                AnswerRecord.tenant_id == tenant_id,
                AnswerRecord.student_id == user_id,
                AnswerRecord.deleted == 0,
                AnswerRecord.is_correct == 0,
                AnswerRecord.created_at >= start,
                AnswerRecord.created_at < end,
                KnowledgePoint.tenant_id == tenant_id,
                KnowledgePoint.deleted == 0,
            )
            .group_by(KnowledgePoint.id, KnowledgePoint.name)
            .order_by(func.count().desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [str(name) for name, _count in rows]

    async def latest_mood(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> str | None:
        stmt = (
            select(MemoryUnit)
            .where(
                MemoryUnit.tenant_id == tenant_id,
                MemoryUnit.user_id == user_id,
                MemoryUnit.deleted == 0,
                MemoryUnit.status == "ACTIVE",
                MemoryUnit.type.in_(["MOOD", "EMOTION"]),
                MemoryUnit.created_at >= start,
                MemoryUnit.created_at < end,
            )
            .order_by(MemoryUnit.id.desc())
            .limit(1)
        )
        unit = (await self._session.execute(stmt)).scalar_one_or_none()
        return unit.content if unit else None

    async def user_message_count(
        self, tenant_id: int, user_id: int, start: datetime, end: datetime
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.tenant_id == tenant_id,
                Message.role == "user",
                Message.created_at >= start,
                Message.created_at < end,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.deleted == 0,
            )
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def add_feedback(
        self,
        tenant_id: int,
        *,
        message_id: int,
        user_id: int,
        type_: str,
        comment: str | None,
        correction: str | None,
    ) -> ChatFeedback:
        feedback = ChatFeedback(
            tenant_id=tenant_id,
            message_id=message_id,
            user_id=user_id,
            type=type_,
            comment=(comment or None),
            corrected_answer=correction,
            status="PENDING",
        )
        self._session.add(feedback)
        await self._session.flush()
        await self._session.refresh(feedback)
        return feedback

    async def list_feedbacks(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> tuple[list[Any], int]:
        conditions = [ChatFeedback.tenant_id == tenant_id]
        if status:
            conditions.append(ChatFeedback.status == status)
        total = (
            await self._session.execute(
                select(func.count()).select_from(ChatFeedback).where(*conditions)
            )
        ).scalar_one()
        stmt = (
            select(
                ChatFeedback,
                Message.content.label("message_content"),
                Message.conversation_id,
            )
            .join(Message, Message.id == ChatFeedback.message_id)
            .where(*conditions)
            .order_by(ChatFeedback.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self._session.execute(stmt)).all()
        return list(rows), int(total)

    async def get_feedback(self, tenant_id: int, feedback_id: int) -> ChatFeedback | None:
        stmt = select(ChatFeedback).where(
            ChatFeedback.id == feedback_id,
            ChatFeedback.tenant_id == tenant_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def mark_feedback_processed(self, tenant_id: int, feedback_id: int) -> None:
        await self._session.execute(
            update(ChatFeedback)
            .where(
                ChatFeedback.id == feedback_id,
                ChatFeedback.tenant_id == tenant_id,
            )
            .values(status="PROCESSED")
        )

    async def add_audit(
        self,
        tenant_id: int,
        *,
        user_id: int | None,
        action: str,
        detail: dict[str, Any],
        trace_id: str | None = None,
    ) -> None:
        self._session.add(
            AuditLog(
                tenant_id=tenant_id,
                operator_id=user_id,
                action=action,
                target_type="XOE",
                after_json=detail,
                trace_id=trace_id,
            )
        )
        await self._session.flush()

    async def commit(self) -> None:
        await self._session.commit()
