"""登录与用户管理相关的请求与响应结构。"""

from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    account: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserBrief(BaseModel):
    id: int
    name: str
    role: str
    tenant_id: int
    permissions: list[str] = Field(default_factory=list)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: UserBrief


class AdminUserOut(BaseModel):
    id: int
    account: str
    name: str
    role: str
    grade_code: str | None = None
    class_code: str | None = None
    status: int = 1
    last_login_at: datetime | None = None
    created_at: datetime | None = None


class AdminUserCreate(BaseModel):
    account: str = Field(min_length=2, max_length=64)
    password: str = Field(default="123456", min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=64)
    role: str = Field(pattern="^(ADMIN|TEACHER|STUDENT)$")
    grade_code: str | None = Field(default=None, max_length=16)
    class_code: str | None = Field(default=None, max_length=32)
    status: int = Field(default=1, ge=0, le=1)


class AdminUserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    role: str | None = Field(default=None, pattern="^(ADMIN|TEACHER|STUDENT)$")
    grade_code: str | None = Field(default=None, max_length=16)
    class_code: str | None = Field(default=None, max_length=32)
    status: int | None = Field(default=None, ge=0, le=1)


class ResetPasswordRequest(BaseModel):
    password: str = Field(min_length=6, max_length=128)


class UserOptions(BaseModel):
    roles: list[str] = Field(default_factory=list)
    grades: list[str] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)
