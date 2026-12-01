"""智教小E 应用服务：安全前置、意图分类、会话持久化、SSE 与日报。

顺序约束：内容安全必须在建会话、落消息之前；模型输出必须复检后再返回。
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.schemas import Page
from app.infrastructure.db.session import SessionFactory
from app.modules.platform.gateway import HTTPProvider, ModelGateway
from app.modules.platform.safety import inspect_input, inspect_output, mask_pii
from app.modules.tutor.classifier import classify_intent
from app.modules.tutor.prompts import build_messages, local_answer
from app.modules.tutor.repository import SqlAlchemyTutorRepository, TutorRepository
from app.modules.tutor.schemas import (
    ChatRequest,
    ChatResponse,
    ChatUsage,
    Citation,
    CitationType,
    ConversationOut,
    DailyReportOut,
    FeedbackItem,
    FeedbackStatus,
    FeedbackType,
    Intent,
    MessageFeedbackOut,
    MessageFeedbackRequest,
    MessageOut,
    SuggestOut,
)
from sqlalchemy.ext.asyncio import AsyncSession

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_BLOCKED_MESSAGE = "该内容无法回答，换个学习问题试试吧"
_FOLLOW_UPS: dict[str, tuple[str, ...]] = {
    "EXPLAIN": ("再举一个例子", "换一种更简单的讲法", "出一道同类题"),
    "GRADE": ("告诉我错在哪里", "给我正确解法", "再出一道相似题"),
    "GENERATE": ("换更难一点的题", "再来一组", "给我解题提示"),
    "SUPPORT": ("帮我制定今天的学习计划", "我有点累怎么调整", "继续刚才的话题"),
}
_STATIC_SUGGESTIONS = (
    "这道题为什么这样做？",
    "帮我看看这道题错在哪",
    "给我出一道同类题",
    "今天怎么安排学习计划",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def _title_of(text: str) -> str:
    cleaned = " ".join((text or "").split())
    return cleaned[:30] or "新的对话"


def _chunks(text: str, size: int = 12) -> list[str]:
    return [text[index : index + size] for index in range(0, len(text), size)] or [""]


def _blocked_reason(action: str) -> str:
    return "SELF_HARM" if action == "ESCALATE" else "CONTENT_RISK"


class TutorService:
    def __init__(self, repo: TutorRepository, session: AsyncSession) -> None:
        self._repo = repo
        self._session = session

    # ---- 对话 ----

    async def chat(
        self,
        tenant_id: int,
        user_id: int,
        payload: ChatRequest,
        trace_id: str = "-",
    ) -> ChatResponse:
        checked = inspect_input(payload.message)
        if not checked.allowed:
            await self._audit_blocked(tenant_id, user_id, checked, trace_id)
            raise AppError(
                ErrorCode.CONTENT_BLOCKED,
                _BLOCKED_MESSAGE,
                details={"action": checked.action, "category": checked.category},
            )

        intent, _confidence, _matched = classify_intent(checked.text)
        conversation = await self._resolve_conversation(
            tenant_id, user_id, payload, checked.text, intent
        )
        now = _now()
        await self._repo.add_message(
            tenant_id,
            conversation_id=conversation.id,
            role="user",
            content=checked.text,
            intent=intent.value,
            trace_id=trace_id,
        )
        assistant = await self._repo.add_message(
            tenant_id,
            conversation_id=conversation.id,
            role="assistant",
            content="",
            intent=intent.value,
            trace_id=trace_id,
        )
        await self._repo.commit()

        try:
            content, citations, usage = await self._generate(
                tenant_id, conversation.id, intent, checked.text, payload
            )
        except AppError:
            assistant.blocked = 1
            assistant.content = "[生成失败]"
            await self._repo.commit()
            raise

        output = inspect_output(content)
        if not output.allowed:
            assistant.blocked = 1
            assistant.content = "[内容已拦截]"
            await self._repo.commit()
            raise AppError(
                ErrorCode.CONTENT_BLOCKED,
                _BLOCKED_MESSAGE,
                details={"action": output.action, "category": output.category},
            )

        assistant.content = output.text
        assistant.citations_json = [citation.model_dump(mode="json") for citation in citations]
        assistant.tokens_in = usage.tokens_in
        assistant.tokens_out = usage.tokens_out
        assistant.latency_ms = usage.latency_ms
        assistant.blocked = 0
        conversation.last_intent = intent.value
        conversation.message_count = int(conversation.message_count or 0) + 2
        conversation.last_message_at = now
        await self._repo.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            message_id=assistant.id,
            intent=intent,
            content=output.text,
            citations=citations,
            usage=usage,
        )

    async def _stream(
        self,
        tenant_id: int,
        user_id: int,
        payload: ChatRequest,
        trace_id: str,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        checked = inspect_input(payload.message)
        if not checked.allowed:
            await self._audit_blocked(tenant_id, user_id, checked, trace_id)
            yield (
                "blocked",
                {
                    "reason_code": _blocked_reason(checked.action),
                    "message": _BLOCKED_MESSAGE,
                },
            )
            return

        intent, _confidence, _matched = classify_intent(checked.text)
        conversation = await self._resolve_conversation(
            tenant_id, user_id, payload, checked.text, intent
        )
        now = _now()
        await self._repo.add_message(
            tenant_id,
            conversation_id=conversation.id,
            role="user",
            content=checked.text,
            intent=intent.value,
            trace_id=trace_id,
        )
        assistant = await self._repo.add_message(
            tenant_id,
            conversation_id=conversation.id,
            role="assistant",
            content="",
            intent=intent.value,
            trace_id=trace_id,
        )
        await self._repo.commit()

        yield ("meta", {"conversation_id": conversation.id, "message_id": assistant.id})
        yield ("intent", {"intent": intent.value})
        yield ("thinking", {"text": "正在分析问题…"})

        try:
            content, citations, usage = await self._generate(
                tenant_id, conversation.id, intent, checked.text, payload
            )
        except AppError as exc:
            assistant.blocked = 1
            assistant.content = "[生成失败]"
            await self._repo.commit()
            yield (
                "blocked",
                {"reason_code": "UPSTREAM_ERROR", "message": exc.message},
            )
            return

        output = inspect_output(content)
        if not output.allowed:
            assistant.blocked = 1
            assistant.content = "[内容已拦截]"
            await self._repo.commit()
            yield (
                "blocked",
                {
                    "reason_code": _blocked_reason(output.action),
                    "message": _BLOCKED_MESSAGE,
                },
            )
            return

        for chunk in _chunks(output.text):
            yield ("token", {"text": chunk})

        assistant.content = output.text
        assistant.citations_json = [citation.model_dump(mode="json") for citation in citations]
        assistant.tokens_in = usage.tokens_in
        assistant.tokens_out = usage.tokens_out
        assistant.latency_ms = usage.latency_ms
        assistant.blocked = 0
        conversation.last_intent = intent.value
        conversation.message_count = int(conversation.message_count or 0) + 2
        conversation.last_message_at = now
        await self._repo.commit()

        yield (
            "done",
            {"usage": usage.model_dump(mode="json")},
        )

    async def _resolve_conversation(
        self,
        tenant_id: int,
        user_id: int,
        payload: ChatRequest,
        text: str,
        intent: Intent,
    ):
        if payload.conversation_id is not None:
            conversation = await self._repo.get_conversation(
                tenant_id, user_id, payload.conversation_id
            )
            if conversation is None:
                raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
            return conversation
        return await self._repo.create_conversation(
            tenant_id,
            user_id=user_id,
            title=_title_of(text),
            intent=intent.value,
            now=_now(),
        )

    async def _audit_blocked(self, tenant_id, user_id, checked, trace_id: str) -> None:
        action = "XOE_ESCALATE" if checked.action == "ESCALATE" else "XOE_INPUT_BLOCKED"
        await self._repo.add_audit(
            tenant_id,
            user_id=user_id,
            action=action,
            detail={"action": checked.action, "category": checked.category},
            trace_id=trace_id,
        )
        await self._repo.commit()

    # ---- 生成 ----

    async def _generate(
        self,
        tenant_id: int,
        conversation_id: int,
        intent: Intent,
        text: str,
        payload: ChatRequest,
    ) -> tuple[str, list[Citation], ChatUsage]:
        started = time.perf_counter()
        citations = await self._citations(tenant_id, intent, text, payload)
        if not settings.model_base_url:
            content = local_answer(
                intent,
                mode=payload.mode,
                grade=payload.grade,
                subject=payload.subject,
            )
            latency = int((time.perf_counter() - started) * 1000)
            return (
                content,
                citations,
                ChatUsage(
                    tokens_in=_estimate_tokens(text),
                    tokens_out=_estimate_tokens(content),
                    latency_ms=latency,
                ),
            )

        history = await self._repo.recent_history(tenant_id, conversation_id)
        messages = build_messages(
            intent=intent,
            text=text,
            history=history,
            grade=payload.grade,
            subject=payload.subject,
            mode=payload.mode,
        )
        model = settings.model_default or "default"
        gateway = ModelGateway(
            providers={model: HTTPProvider(settings.model_base_url, settings.model_api_key)},
            default_models=(model,),
        )
        try:
            response = await gateway.chat(
                "chat",
                messages,
                temperature=0.3,
                max_tokens=1024,
                timeout=float(settings.model_timeout_seconds),
                tenant_id=tenant_id,
            )
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - 上游异常统一收敛为 UPSTREAM
            raise AppError(ErrorCode.UPSTREAM, "模型服务暂不可用，请稍后重试") from exc

        latency = response.latency_ms or int((time.perf_counter() - started) * 1000)
        return (
            response.text,
            citations,
            ChatUsage(
                tokens_in=response.prompt_tokens,
                tokens_out=response.completion_tokens,
                latency_ms=latency,
            ),
        )

    async def _citations(
        self,
        tenant_id: int,
        intent: Intent,
        text: str,
        payload: ChatRequest,
    ) -> list[Citation]:
        # —— R5 向量 RAG：优先 Chroma 检索，不可用时降级 MySQL LIKE ——
        vector_hits: list[Citation] = []
        try:
            from app.modules.knowledge.vector_store import VectorStore

            store = VectorStore()
            if store.available:
                kp_results = await store.query(
                    "knowledge_points",
                    query_texts=[text],
                    n_results=3,
                    where={"tenant_id": tenant_id},
                )
                for hit in kp_results[0]:
                    meta = hit.metadata
                    if meta.get("source") != "knowledge_point":
                        continue
                    vector_hits.append(
                        Citation(
                            type=CitationType.KNOWLEDGE,
                            title=hit.metadata.get("title") or "",
                            location=(
                                f"知识点 {meta.get('subject_code', '')} · L{meta.get('level', '')}"
                            ),
                            snippet="",
                        )
                    )

                if intent == Intent.GENERATE:
                    q_results = await store.query(
                        "questions",
                        query_texts=[text],
                        n_results=2,
                        where={"tenant_id": tenant_id},
                    )
                    for hit in q_results[0]:
                        meta = hit.metadata
                        vector_hits.append(
                            Citation(
                                type=CitationType.QUESTION,
                                title=f"题目 #{hit.id}",
                                location="题库",
                                snippet=hit.metadata.get("title", "")[:80],
                            )
                        )
        except Exception:  # noqa: S110 - Chroma 任何异常都静默降级
            pass

        # Chroma 有足够结果时直接用
        if len(vector_hits) >= 2:
            # 填补齐 Citation.title（VectorHit 没带 title 字段，用 vector query 附带 document）
            return vector_hits[:5]

        # —— 降级：原有 MySQL LIKE 检索 ——
        points = await self._repo.search_knowledge(
            tenant_id,
            subject=payload.subject,
            keyword=None if payload.subject else text[:20],
        )
        citations = [
            Citation(
                type=CitationType.KNOWLEDGE,
                title=point.name,
                location=f"知识点 {point.code}",
                snippet=f"{point.subject_code} · L{point.level}",
            )
            for point in points
        ]
        if intent == Intent.GENERATE:
            question = await self._repo.latest_question(
                tenant_id, subject=payload.subject, grade=payload.grade
            )
            if question is not None:
                citations.append(
                    Citation(
                        type=CitationType.QUESTION,
                        title=f"题目 #{question.id}",
                        location="题库",
                        snippet=(question.stem or "")[:80],
                    )
                )
        return citations[:5]

    # ---- 会话与消息 ----

    async def list_conversations(
        self, tenant_id: int, user_id: int, *, page: int, page_size: int
    ) -> Page[ConversationOut]:
        rows, total = await self._repo.list_conversations(
            tenant_id, user_id, page=page, page_size=page_size
        )
        items = [
            ConversationOut(
                id=row.id,
                title=row.title,
                last_intent=row.last_intent,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return Page(list=items, page=page, page_size=page_size, total=total)

    async def list_messages(
        self,
        tenant_id: int,
        user_id: int,
        conversation_id: int,
        *,
        page: int,
        page_size: int,
    ) -> Page[MessageOut]:
        conversation = await self._repo.get_conversation(tenant_id, user_id, conversation_id)
        if conversation is None:
            raise AppError(ErrorCode.NOT_FOUND, "会话不存在")
        rows, total = await self._repo.list_messages(
            tenant_id, user_id, conversation_id, page=page, page_size=page_size
        )
        items = [
            MessageOut(
                id=row.id,
                role=row.role,
                content=row.content,
                intent=row.intent,
                citations=[
                    Citation.model_validate(raw)
                    for raw in (row.citations_json or [])
                    if isinstance(raw, dict)
                ],
                blocked=bool(row.blocked),
                created_at=row.created_at,
            )
            for row in rows
        ]
        return Page(list=items, page=page, page_size=page_size, total=total)

    # ---- 联想与追问 ----

    async def suggest(self, tenant_id: int, query: str) -> SuggestOut:
        text = (query or "").strip()
        if not text:
            raise AppError(ErrorCode.BAD_REQUEST, "联想词不能为空")
        points = await self._repo.search_knowledge(tenant_id, subject=None, keyword=text, limit=5)
        items: list[str] = []
        for point in points:
            items.append(f"{point.name}怎么理解？")
        for phrase in _STATIC_SUGGESTIONS:
            if text in phrase or not points:
                items.append(phrase)
        unique = list(dict.fromkeys(items))
        return SuggestOut(items=unique[:5])

    async def follow_ups(self, tenant_id: int, user_id: int, message_id: int) -> SuggestOut:
        message = await self._repo.get_owned_message(tenant_id, user_id, message_id)
        if message is None:
            raise AppError(ErrorCode.NOT_FOUND, "消息不存在")
        intent = (message.intent or "SUPPORT").upper()
        items = list(_FOLLOW_UPS.get(intent, _FOLLOW_UPS["SUPPORT"]))
        return SuggestOut(items=items)

    # ---- 日报 ----

    async def daily_report(self, tenant_id: int, user_id: int, day: str | None) -> DailyReportOut:
        target = date.fromisoformat(day) if day else datetime.now(_SHANGHAI).date()
        start_local = datetime.combine(target, dtime.min, tzinfo=_SHANGHAI)
        end_local = start_local + timedelta(days=1)
        start = start_local.astimezone(UTC).replace(tzinfo=None)
        end = end_local.astimezone(UTC).replace(tzinfo=None)

        total, correct, graded = await self._repo.practice_stats(tenant_id, user_id, start, end)
        rate = round(correct / graded, 4) if graded else 0
        weak = await self._repo.weak_points(tenant_id, user_id, start, end)
        mood = await self._repo.latest_mood(tenant_id, user_id, start, end)
        asked = await self._repo.user_message_count(tenant_id, user_id, start, end)

        highlights: list[str] = []
        if total:
            highlights.append(f"完成 {total} 道练习")
        if graded:
            highlights.append(f"正确率达到 {rate:.0%}")
        if asked:
            highlights.append(f"主动提问 {asked} 次")
        if not highlights:
            highlights.append("今天还没有练习记录，先完成一道题热身吧")
        highlights = [mask_pii(item)[0] for item in highlights]

        return DailyReportOut(
            date=target,
            practice_count=total,
            correct_rate=rate,
            weak_points=weak,
            mood_summary=mask_pii(mood)[0] if mood else None,
            highlights=highlights,
        )

    # ---- 反馈 ----

    async def feedback(
        self,
        tenant_id: int,
        user_id: int,
        message_id: int,
        payload: MessageFeedbackRequest,
    ) -> MessageFeedbackOut:
        message = await self._repo.get_owned_message(tenant_id, user_id, message_id)
        if message is None:
            raise AppError(ErrorCode.NOT_FOUND, "消息不存在")
        if message.role != "assistant":
            raise AppError(ErrorCode.BAD_REQUEST, "只能对助手回复进行反馈")
        if payload.type == FeedbackType.CORRECTION and not (payload.correction or "").strip():
            raise AppError(ErrorCode.BAD_REQUEST, "纠错反馈必须填写正确内容")

        feedback = await self._repo.add_feedback(
            tenant_id,
            message_id=message.id,
            user_id=user_id,
            type_=payload.type.value,
            comment=payload.reason,
            correction=payload.correction,
        )
        await self._repo.commit()
        return MessageFeedbackOut(
            feedback_id=feedback.id,
            message_id=message.id,
            type=payload.type,
            status=FeedbackStatus(feedback.status),
        )

    # ---- 反馈处理队列（教师端） ----

    async def list_feedbacks(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
    ) -> Page[FeedbackItem]:
        rows, total = await self._repo.list_feedbacks(
            tenant_id,
            page=page,
            page_size=page_size,
            status=(status or "").upper() or None,
        )
        items = [
            FeedbackItem(
                feedback_id=feedback.id,
                message_id=feedback.message_id,
                conversation_id=int(conversation_id),
                user_id=feedback.user_id,
                type=FeedbackType(feedback.type),
                status=FeedbackStatus(feedback.status),
                reason=feedback.comment,
                correction=feedback.corrected_answer,
                message_content=content or "",
                created_at=feedback.created_at,
            )
            for feedback, content, conversation_id in rows
        ]
        return Page(list=items, page=page, page_size=page_size, total=total)

    async def process_feedback(self, tenant_id: int, feedback_id: int) -> MessageFeedbackOut:
        feedback = await self._repo.get_feedback(tenant_id, feedback_id)
        if feedback is None:
            raise AppError(ErrorCode.NOT_FOUND, "反馈不存在")
        if feedback.status != "PROCESSED":
            await self._repo.mark_feedback_processed(tenant_id, feedback_id)
            await self._repo.commit()
            feedback.status = "PROCESSED"
        return MessageFeedbackOut(
            feedback_id=feedback.id,
            message_id=feedback.message_id,
            type=FeedbackType(feedback.type),
            status=FeedbackStatus(feedback.status),
        )


async def stream_chat(
    tenant_id: int,
    user_id: int,
    payload: ChatRequest,
    trace_id: str = "-",
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """SSE 入口：自建会话，避免流式响应期间请求级 session 提前关闭。"""
    async with SessionFactory() as session:
        service = TutorService(SqlAlchemyTutorRepository(session), session)
        async for item in service._stream(tenant_id, user_id, payload, trace_id):
            yield item


__all__ = ["TutorService", "stream_chat"]
