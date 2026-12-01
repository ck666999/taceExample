"""通用响应结构：与 OpenAPI 契约保持一致，禁止各模块自定义响应外壳。"""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(from_attributes=True)

    code: int = 0
    message: str = "ok"
    data: T | None = None
    trace_id: str = "-"


class PageMeta(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    total: int = 0


class Page(BaseModel, Generic[T]):
    """分页结构。对外字段名保持契约中的 list，内部用 items 避免与内置类型冲突。"""

    model_config = ConfigDict(populate_by_name=True)

    items: list[T] = Field(default_factory=list, alias="list", serialization_alias="list")
    page: int = 1
    page_size: int = 20
    total: int = 0


class TaskRef(BaseModel):
    task_id: int
    status: str = "PENDING"


class IdName(BaseModel):
    id: int
    name: str
