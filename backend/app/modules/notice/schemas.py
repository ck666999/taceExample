"""通知 DTO：发布、阅读与未读统计。"""

from datetime import datetime

from pydantic import BaseModel, Field


class NoticeOut(BaseModel):
    id: int
    title: str
    content: str
    scope: str
    grade_code: str | None = None
    class_code: str | None = None
    status: str
    publisher_id: int
    publisher_name: str | None = None
    published_at: datetime | None = None
    created_at: datetime | None = None
    is_read: bool = False
    read_count: int = 0


class NoticeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=5000)
    scope: str = Field(default="ALL", pattern="^(ALL|GRADE|CLASS)$")
    grade_code: str | None = Field(default=None, max_length=16)
    class_code: str | None = Field(default=None, max_length=32)


class NoticeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    content: str | None = Field(default=None, min_length=1, max_length=5000)
    scope: str | None = Field(default=None, pattern="^(ALL|GRADE|CLASS)$")
    grade_code: str | None = Field(default=None, max_length=16)
    class_code: str | None = Field(default=None, max_length=32)


class UnreadCount(BaseModel):
    count: int = 0
