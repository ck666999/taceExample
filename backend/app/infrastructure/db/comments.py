"""集中声明表注释，与迁移 0007 保持一致。

ORM 模型本身不承载注释，此处统一挂到 Table 元数据上，
避免 `alembic check` 把数据库中的注释误判为「需要删除」。
"""

from app.infrastructure.db.base import Base
from app.modules.exam.models import AnswerRecord, Exam, ExamParticipant, Paper, PaperQuestion
from app.modules.grading.models import GradingReviewLog, GradingTask
from app.modules.identity.models import SysFile, SysTenant, SysUser
from app.modules.memory.models import MemoryUnit
from app.modules.notice.models import Notice, NoticeRead
from app.modules.platform.models import AiCallLog, AiTask, AuditLog, OutboxEvent
from app.modules.question.models import (
    KnowledgePoint,
    Question,
    QuestionKnowledge,
    QuestionOption,
)
from app.modules.tutor.models import ChatFeedback, Conversation, Message

TABLE_COMMENTS = {
    Question: "题目",
    QuestionOption: "题目选项",
    KnowledgePoint: "知识点",
    QuestionKnowledge: "题目-知识点关联",
    SysTenant: "租户（学校）",
    SysUser: "用户（教师/学生/管理员）",
    SysFile: "文件元数据",
    Paper: "试卷",
    PaperQuestion: "试卷题目快照",
    Exam: "考试",
    ExamParticipant: "应考名单",
    AnswerRecord: "答题记录",
    GradingTask: "阅卷分片任务",
    GradingReviewLog: "改分审计",
    Conversation: "小E 会话",
    Message: "小E 消息",
    MemoryUnit: "记忆单元",
    ChatFeedback: "对话反馈",
    Notice: "通知公告",
    NoticeRead: "通知已读回执",
    AiTask: "异步任务",
    AiCallLog: "模型调用日志",
    OutboxEvent: "消息投递箱",
    AuditLog: "审计日志",
}


def apply_table_comments() -> None:
    for model, comment in TABLE_COMMENTS.items():
        model.__table__.comment = comment


def assert_all_tables_covered() -> None:
    """新增表但忘记登记注释时，让迁移检查尽早失败。"""
    missing = set(Base.metadata.tables) - {model.__table__.name for model in TABLE_COMMENTS}
    if missing:
        raise RuntimeError(f"以下表缺少注释登记：{sorted(missing)}")


apply_table_comments()
