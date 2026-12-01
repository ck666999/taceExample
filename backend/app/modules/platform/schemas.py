"""异步任务 DTO。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    biz_type: str
    biz_key: str
    status: str
    retry_cnt: int
    error_msg: str | None = None
    payload_json: dict[str, Any] | None = None
    result_json: dict[str, Any] | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class FileRef(BaseModel):
    file_id: int
    name: str
    size: int
    content_type: str
    url: str


class FileItem(FileRef):
    biz_type: str = "OTHER"
    uploaded_by: int | None = None
    created_at: datetime | None = None


class Metrics(BaseModel):
    active_users: int = 0
    questions_created: int = 0
    papers_created: int = 0
    exams_graded: int = 0
    avg_first_token_ms: int = 0
    cost_cny: float = 0
