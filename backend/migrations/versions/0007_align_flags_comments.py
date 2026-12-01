"""align flag columns to TINYINT and add table comments

Revision ID: 0007_align_flags_comments
Revises: 0006_platform
Create Date: 2026-11-28

说明：
- 0001–0006 已建表，本版用 ALTER 收敛标记字段类型与表注释，不改写历史迁移。
- 仅修改「0/1 或小整数」标记列；计数、时长、分值等仍保持 INT/DECIMAL。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007_align_flags_comments"
down_revision: str | None = "0006_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (表, 列, 是否可空, 默认值 SQL 字面量)
FLAG_COLUMNS: list[tuple[str, str, bool, str | None]] = [
    ("question", "deleted", False, "0"),
    ("question_option", "is_correct", False, "0"),
    ("knowledge_point", "level", False, "1"),
    ("knowledge_point", "is_atomic", False, "0"),
    ("knowledge_point", "deleted", False, "0"),
    ("sys_tenant", "status", False, "1"),
    ("sys_tenant", "deleted", False, "0"),
    ("sys_user", "status", False, "1"),
    ("sys_user", "deleted", False, "0"),
    ("sys_file", "status", False, "1"),
    ("sys_file", "deleted", False, "0"),
    ("paper", "deleted", False, "0"),
    ("exam", "deleted", False, "0"),
    ("answer_record", "is_correct", True, None),
    ("answer_record", "deleted", False, "0"),
    ("grading_task", "deleted", False, "0"),
    ("conversation", "status", False, "1"),
    ("conversation", "deleted", False, "0"),
    ("message", "blocked", False, "0"),
    ("memory_unit", "importance", False, "3"),
    ("memory_unit", "deleted", False, "0"),
    ("ai_task", "deleted", False, "0"),
]

TABLE_COMMENTS: list[tuple[str, str]] = [
    ("question", "题目"),
    ("question_option", "题目选项"),
    ("knowledge_point", "知识点"),
    ("question_knowledge", "题目-知识点关联"),
    ("sys_tenant", "租户（学校）"),
    ("sys_user", "用户（教师/学生/管理员）"),
    ("sys_file", "文件元数据"),
    ("paper", "试卷"),
    ("paper_question", "试卷题目快照"),
    ("exam", "考试"),
    ("exam_participant", "应考名单"),
    ("answer_record", "答题记录"),
    ("grading_task", "阅卷分片任务"),
    ("grading_review_log", "改分审计"),
    ("conversation", "小E 会话"),
    ("message", "小E 消息"),
    ("memory_unit", "记忆单元"),
    ("chat_feedback", "对话反馈"),
    ("ai_task", "异步任务"),
    ("ai_call_log", "模型调用日志"),
    ("outbox_event", "消息投递箱"),
    ("audit_log", "审计日志"),
]


def _alter(table: str, column: str, nullable: bool, default: str | None, type_sql: str) -> None:
    null_sql = "NULL" if nullable else "NOT NULL"
    default_sql = f" DEFAULT {default}" if default is not None else ""
    op.execute(
        f"ALTER TABLE `{table}` MODIFY COLUMN `{column}` {type_sql} {null_sql}{default_sql}"
    )


def upgrade() -> None:
    for table, column, nullable, default in FLAG_COLUMNS:
        _alter(table, column, nullable, default, "TINYINT")
    for table, comment in TABLE_COMMENTS:
        op.execute(f"ALTER TABLE `{table}` COMMENT = '{comment}'")


def downgrade() -> None:
    for table, _ in TABLE_COMMENTS:
        op.execute(f"ALTER TABLE `{table}` COMMENT = ''")
    for table, column, nullable, default in FLAG_COLUMNS:
        _alter(table, column, nullable, default, "INT")
