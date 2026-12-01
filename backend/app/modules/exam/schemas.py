"""试卷与考试 DTO：字段与 OpenAPI 契约一一对应，禁止在此做业务判断。"""

from datetime import datetime
from enum import StrEnum

from app.modules.question.schemas import OptionOut, QuestionType
from pydantic import BaseModel, Field


class PaperStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class ExamStatus(StrEnum):
    CREATED = "CREATED"
    ONGOING = "ONGOING"
    FINISHED = "FINISHED"
    GRADED = "GRADED"


class IssueLevel(StrEnum):
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"


class PaperCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    grade: str = Field(examples=["C2"])
    subject: str = Field(examples=["MATH"])


class PaperQuestionItem(BaseModel):
    question_id: int
    score: float = Field(gt=0, le=999.99)
    sort_no: int = Field(ge=1)


class PaperQuestionsRequest(BaseModel):
    items: list[PaperQuestionItem] = Field(default_factory=list)


class PaperQuestionOut(BaseModel):
    question_id: int
    score: float
    sort_no: int


class PaperOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    grade: str
    subject: str
    total_score: float
    status: PaperStatus
    questions: list[PaperQuestionOut] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    code: str
    level: IssueLevel
    message: str
    question_ids: list[int] = Field(default_factory=list)


class PaperValidation(BaseModel):
    passed: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class AssembleRule(BaseModel):
    """规则组卷的一条配比规则：题型/知识点/难度区间 + 题量 + 每题分值。"""

    count: int = Field(ge=1, le=100)
    type: QuestionType | None = None
    kp_ids: list[int] = Field(default_factory=list)
    min_difficulty: float | None = Field(default=None, ge=0, le=1)
    max_difficulty: float | None = Field(default=None, ge=0, le=1)
    score: float = Field(gt=0, le=999.99)


class AssembleMode(StrEnum):
    APPEND = "APPEND"
    REPLACE = "REPLACE"


class PaperAssembleRequest(BaseModel):
    rules: list[AssembleRule] = Field(min_length=1)
    mode: AssembleMode = AssembleMode.REPLACE
    preview: bool = False


class AssembleItem(BaseModel):
    question_id: int
    stem: str
    type: QuestionType
    difficulty: float
    score: float
    sort_no: int
    kp_ids: list[int] = Field(default_factory=list)


class PaperAssembleResult(BaseModel):
    preview: bool
    paper_id: int
    items: list[AssembleItem] = Field(default_factory=list)
    total_score: float
    question_count: int


class ExamCreate(BaseModel):
    paper_id: int
    name: str = Field(min_length=1, max_length=128)
    start_at: datetime | None = None
    end_at: datetime | None = None


class ExamUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    start_at: datetime | None = None
    end_at: datetime | None = None


class ExamOut(BaseModel):
    id: int
    paper_id: int
    name: str
    status: ExamStatus
    start_at: datetime | None = None
    end_at: datetime | None = None


class ExamQuestionOut(BaseModel):
    question_id: int
    stem: str
    type: QuestionType
    score: float
    sort_no: int
    options: list[OptionOut] = Field(default_factory=list)


class ExamPaperOut(BaseModel):
    exam_id: int
    name: str
    total_score: float
    duration_minutes: int
    questions: list[ExamQuestionOut] = Field(default_factory=list)


class ParticipantOut(BaseModel):
    student_id: int
    name: str
    class_code: str | None = None


class ParticipantList(BaseModel):
    items: list[ParticipantOut] = Field(default_factory=list)
    total: int = 0


class ParticipantUpdate(BaseModel):
    student_ids: list[int] = Field(min_length=1)


class MyExamOut(BaseModel):
    """学生视角的考试卡片：含提交状态与得分（GRADED 后返回）。"""

    exam_id: int
    name: str
    status: ExamStatus
    start_at: datetime | None = None
    end_at: datetime | None = None
    submitted: bool = False
    submitted_at: datetime | None = None
    total_score: float | None = None


class AnswerItem(BaseModel):
    question_id: int
    answer: str
    duration_ms: int | None = Field(default=None, ge=0)
    change_cnt: int = Field(default=0, ge=0)


class SubmitRequest(BaseModel):
    answers: list[AnswerItem] = Field(default_factory=list)


class SubmitResult(BaseModel):
    submitted: bool
    count: int
    submitted_at: datetime
