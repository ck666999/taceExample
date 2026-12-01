"""智教小E 接入层：只做参数接收、依赖装配、SSE 编码与 DTO 返回。"""

import json

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.tutor.repository import SqlAlchemyTutorRepository
from app.modules.tutor.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationOut,
    DailyReportOut,
    FeedbackItem,
    MessageFeedbackOut,
    MessageFeedbackRequest,
    MessageOut,
    SuggestOut,
)
from app.modules.tutor.service import TutorService, stream_chat
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> TutorService:
    return TutorService(SqlAlchemyTutorRepository(session), session)


@router.post("/chat", response_model=ApiResponse[ChatResponse], summary="非流式对话")
async def chat(
    payload: ChatRequest,
    request: Request,
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[ChatResponse]:
    trace_id = getattr(request.state, "trace_id", "-")
    data = await service.chat(principal.tenant_id, principal.user_id, payload, trace_id)
    return ApiResponse(data=data)


@router.post(
    "/chat/stream",
    summary="流式对话（SSE）",
    response_class=StreamingResponse,
)
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    principal: Principal = Depends(require_permissions("xoe:chat")),
) -> StreamingResponse:
    trace_id = getattr(request.state, "trace_id", "-")

    async def event_generator():
        async for event, data in stream_chat(
            principal.tenant_id, principal.user_id, payload, trace_id
        ):
            body = json.dumps(data, ensure_ascii=False)
            yield f"event: {event}\ndata: {body}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/conversations",
    response_model=ApiResponse[Page[ConversationOut]],
    summary="会话列表",
)
async def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[Page[ConversationOut]]:
    data = await service.list_conversations(
        principal.tenant_id, principal.user_id, page=page, page_size=page_size
    )
    return ApiResponse(data=data)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ApiResponse[Page[MessageOut]],
    summary="消息历史",
)
async def list_messages(
    conversation_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[Page[MessageOut]]:
    data = await service.list_messages(
        principal.tenant_id,
        principal.user_id,
        conversation_id,
        page=page,
        page_size=page_size,
    )
    return ApiResponse(data=data)


@router.get("/suggest", response_model=ApiResponse[SuggestOut], summary="输入联想")
async def suggest(
    q: str = Query(min_length=1),
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[SuggestOut]:
    return ApiResponse(data=await service.suggest(principal.tenant_id, q))


@router.get("/follow-ups", response_model=ApiResponse[SuggestOut], summary="追问推荐")
async def follow_ups(
    message_id: int = Query(ge=1),
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[SuggestOut]:
    data = await service.follow_ups(principal.tenant_id, principal.user_id, message_id)
    return ApiResponse(data=data)


@router.get(
    "/daily-report",
    response_model=ApiResponse[DailyReportOut],
    summary="小E 日报",
)
async def daily_report(
    date_: str | None = Query(default=None, alias="date"),
    principal: Principal = Depends(require_permissions("xoe:report")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[DailyReportOut]:
    data = await service.daily_report(principal.tenant_id, principal.user_id, date_)
    return ApiResponse(data=data)


@router.post(
    "/messages/{message_id}/feedback",
    response_model=ApiResponse[MessageFeedbackOut],
    summary="消息反馈",
)
async def message_feedback(
    message_id: int,
    payload: MessageFeedbackRequest,
    principal: Principal = Depends(require_permissions("xoe:chat")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[MessageFeedbackOut]:
    data = await service.feedback(principal.tenant_id, principal.user_id, message_id, payload)
    return ApiResponse(data=data)


@router.get(
    "/feedbacks",
    response_model=ApiResponse[Page[FeedbackItem]],
    summary="反馈处理队列（教师端）",
)
async def list_feedbacks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_: str | None = Query(default=None, alias="status"),
    principal: Principal = Depends(require_permissions("xoe:feedback")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[Page[FeedbackItem]]:
    data = await service.list_feedbacks(
        principal.tenant_id,
        page=page,
        page_size=page_size,
        status=status_,
    )
    return ApiResponse(data=data)


@router.post(
    "/feedbacks/{feedback_id}/process",
    response_model=ApiResponse[MessageFeedbackOut],
    summary="标记反馈已处理",
)
async def process_feedback(
    feedback_id: int,
    principal: Principal = Depends(require_permissions("xoe:feedback")),
    service: TutorService = Depends(get_service),
) -> ApiResponse[MessageFeedbackOut]:
    data = await service.process_feedback(principal.tenant_id, feedback_id)
    return ApiResponse(data=data)
