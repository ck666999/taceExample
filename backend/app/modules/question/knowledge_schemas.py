"""知识点 DTO（扩展接口，OpenAPI 暂未定义）。"""

from pydantic import BaseModel, Field


class KnowledgePointCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    subject: str = Field(min_length=1, max_length=16)
    parent_id: int | None = None
    level: int | None = Field(default=None, ge=1, le=10)
    is_atomic: bool = False


class KnowledgePointUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    subject: str | None = Field(default=None, min_length=1, max_length=16)
    parent_id: int | None = None
    level: int | None = Field(default=None, ge=1, le=10)
    is_atomic: bool | None = None


class KnowledgePointOut(BaseModel):
    id: int
    code: str
    name: str
    subject: str
    parent_id: int | None = None
    level: int = 1
    is_atomic: bool = False
