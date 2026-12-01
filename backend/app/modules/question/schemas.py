"""题目模块 DTO：字段与 OpenAPI 契约一一对应，禁止在此做业务判断。"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class QuestionType(StrEnum):
    SINGLE = "SINGLE"
    MULTI = "MULTI"
    JUDGE = "JUDGE"
    FILL = "FILL"
    SHORT = "SHORT"
    CALC = "CALC"


class QuestionSource(StrEnum):
    AI = "AI"
    MANUAL = "MANUAL"
    IMPORT = "IMPORT"


class QualityStatus(StrEnum):
    PENDING = "PENDING"
    PASS = "PASS"
    LOW = "LOW"
    REVIEWING = "REVIEWING"


class PublishStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class OptionIn(BaseModel):
    key: str = Field(min_length=1, max_length=8, examples=["A"])
    content: str
    is_correct: bool = False


class OptionOut(BaseModel):
    key: str
    content: str


class QuestionCreate(BaseModel):
    stem: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    analysis: str | None = None
    grade: str = Field(examples=["C2"])
    subject: str = Field(examples=["MATH"])
    type: QuestionType
    difficulty: float = Field(default=0.5, ge=0, le=1)
    options: list[OptionIn] = Field(default_factory=list)
    kp_ids: list[int] = Field(default_factory=list)


class QuestionOut(BaseModel):
    id: int
    stem: str
    answer: str
    analysis: str | None
    grade: str
    subject: str
    type: QuestionType
    difficulty: float
    source: QuestionSource
    quality_status: QualityStatus
    publish_status: PublishStatus
    options: list[OptionOut] = Field(default_factory=list)
    kp_ids: list[int] = Field(default_factory=list)
    created_at: datetime


class GenerateMode(StrEnum):
    PARAM = "PARAM"
    FILE = "FILE"


class QuestionGenerateRequest(BaseModel):
    mode: GenerateMode = GenerateMode.PARAM
    file_id: int | None = None
    grade: str
    subject: str
    type: QuestionType
    difficulty: float = Field(default=0.5, ge=0, le=1)
    kp_ids: list[int] = Field(default_factory=list)
    count: int = Field(default=1, ge=1, le=20)
    async_: bool = Field(default=True, alias="async")


class CheckAnswerRequest(BaseModel):
    answer: str
    duration_ms: int | None = Field(default=None, ge=0)
    change_cnt: int = Field(default=0, ge=0)


class CheckAnswerResult(BaseModel):
    question_id: int
    correct: bool | None
    expected: str
    explain: str | None = None


class ReviewDecision(StrEnum):
    PASS = "PASS"
    REJECT = "REJECT"


class ReviewDecisionRequest(BaseModel):
    decision: ReviewDecision
    reason: str | None = None


class ReviewIssue(BaseModel):
    category: str
    suggestion: str


class AnswerAnalysis(BaseModel):
    question_id: int
    correct: bool | None = None
    knowledge_points: list[str] = Field(default_factory=list)
    error_type: str | None = None
    better_solution: str | None = None
    next_steps: list[str] = Field(default_factory=list)


class ImportRowError(BaseModel):
    row: int
    field: str | None = None
    code: str
    message: str


class ImportReport(BaseModel):
    total: int = 0
    success: int = 0
    failed: int = 0
    errors: list[ImportRowError] = Field(default_factory=list)


class QuestionStats(BaseModel):
    """题库统计（扩展接口，OpenAPI 暂未定义）。"""

    total: int = 0
    by_publish_status: dict[str, int] = Field(default_factory=dict)
    by_quality_status: dict[str, int] = Field(default_factory=dict)
    by_type: dict[str, int] = Field(default_factory=dict)
    by_difficulty: dict[str, int] = Field(default_factory=dict)
