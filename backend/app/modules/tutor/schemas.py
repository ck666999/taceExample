"""智教小E DTO：字段与 OpenAPI 契约一一对应，禁止在此做业务判断。"""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ChatMode(StrEnum):
    GUIDED = "GUIDED"
    DIRECT = "DIRECT"


class Intent(StrEnum):
    GENERATE = "GENERATE"
    GRADE = "GRADE"
    EXPLAIN = "EXPLAIN"
    SUPPORT = "SUPPORT"


class CitationType(StrEnum):
    TEXTBOOK = "TEXTBOOK"
    QUESTION = "QUESTION"
    KNOWLEDGE = "KNOWLEDGE"


class FeedbackType(StrEnum):
    ACCURATE = "ACCURATE"
    INACCURATE = "INACCURATE"
    CORRECTION = "CORRECTION"


class FeedbackStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"


class ChatRequest(BaseModel):
    conversation_id: int | None = None
    message: str = Field(min_length=1, max_length=4000)
    mode: ChatMode = ChatMode.GUIDED
    grade: str | None = None
    subject: str | None = None


class Citation(BaseModel):
    type: CitationType
    title: str = ""
    location: str = ""
    snippet: str = ""


class ChatUsage(BaseModel):
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0


class ChatResponse(BaseModel):
    conversation_id: int
    message_id: int
    intent: Intent
    content: str
    citations: list[Citation] = Field(default_factory=list)
    usage: ChatUsage = Field(default_factory=ChatUsage)


class ConversationOut(BaseModel):
    id: int
    title: str | None = None
    last_intent: str | None = None
    updated_at: datetime


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    intent: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    blocked: bool = False
    created_at: datetime


class SuggestOut(BaseModel):
    items: list[str] = Field(default_factory=list)


class DailyReportOut(BaseModel):
    date: date
    practice_count: int = 0
    correct_rate: float = 0
    weak_points: list[str] = Field(default_factory=list)
    mood_summary: str | None = None
    highlights: list[str] = Field(default_factory=list)


class MessageFeedbackRequest(BaseModel):
    type: FeedbackType
    correction: str | None = None
    reason: str | None = Field(default=None, max_length=512)


class MessageFeedbackOut(BaseModel):
    feedback_id: int
    message_id: int
    type: FeedbackType
    status: FeedbackStatus = FeedbackStatus.PENDING


class FeedbackItem(BaseModel):
    feedback_id: int
    message_id: int
    conversation_id: int
    user_id: int
    type: FeedbackType
    status: FeedbackStatus
    reason: str | None = None
    correction: str | None = None
    message_content: str = ""
    created_at: datetime
