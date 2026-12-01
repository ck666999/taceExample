"""阅卷与成绩 DTO：字段与 OpenAPI 契约一一对应，禁止在此做业务判断。"""

from enum import StrEnum

from pydantic import BaseModel, Field


class GradingTaskStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class GradingTaskOut(BaseModel):
    task_id: int
    exam_id: int
    status: GradingTaskStatus
    total: int = 0
    done: int = 0
    failed: int = 0


class RubricItem(BaseModel):
    item: str
    score: float = 0
    max: float = 0
    reason: str = ""


class ReviewItem(BaseModel):
    answer_id: int
    question_id: int
    student_id: int
    stem: str = ""
    type: str = ""
    answer: str = ""
    score: float | None = None
    max_score: float
    confidence: float | None = None
    needs_human: bool = False
    rubric: list[RubricItem] = Field(default_factory=list)


class ReviewQueue(BaseModel):
    items: list[ReviewItem] = Field(default_factory=list)
    total: int = 0


class ScoreStatus(StrEnum):
    PENDING = "PENDING"
    GRADING = "GRADING"
    REVIEWING = "REVIEWING"
    DONE = "DONE"


class ScoreRow(BaseModel):
    student_id: int
    name: str
    total_score: float | None = None
    objective_score: float | None = None
    subjective_score: float | None = None
    status: ScoreStatus = ScoreStatus.PENDING


class ScoreUpdateRequest(BaseModel):
    score: float
    reason: str = ""


class QuestionStat(BaseModel):
    question_id: int
    correct_rate: float = 0
    avg_score: float = 0


class ReportStats(BaseModel):
    avg: float = 0
    max: float = 0
    min: float = 0
    pass_rate: float = 0


class ScoreBucket(BaseModel):
    label: str
    min_score: float
    max_score: float
    count: int = 0
    ratio: float = 0


class KnowledgePointStat(BaseModel):
    kp_id: int
    name: str
    correct_rate: float = 0
    avg_score: float = 0
    full_score: float = 0


class Report(BaseModel):
    exam_id: int
    stats: ReportStats
    questions: list[QuestionStat] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    score_distribution: list[ScoreBucket] = Field(default_factory=list)
    knowledge_points: list[KnowledgePointStat] = Field(default_factory=list)


class ScoreRelease(BaseModel):
    exam_id: int
    status: str
    published: bool


class MyScoreQuestion(BaseModel):
    question_id: int
    sort_no: int
    stem: str = ""
    type: str = ""
    max_score: float
    score: float = 0
    answer: str = ""
    correct_answer: str = ""
    analysis: str = ""


class MyScore(BaseModel):
    exam_id: int
    name: str
    total_score: float = 0
    full_score: float = 0
    questions: list[MyScoreQuestion] = Field(default_factory=list)
