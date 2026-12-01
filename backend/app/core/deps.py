"""请求级依赖：租户与身份只从 JWT 解析，禁止从查询参数取。"""

from dataclasses import dataclass

import jwt
from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.permissions import has_permission
from fastapi import Depends, Header


@dataclass(frozen=True)
class Principal:
    user_id: int
    tenant_id: int
    roles: tuple[str, ...]


def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except jwt.ExpiredSignatureError as exc:
        raise AppError(ErrorCode.UNAUTHORIZED, "登录已过期") from exc
    except jwt.PyJWTError as exc:
        raise AppError(ErrorCode.UNAUTHORIZED, "无效凭证") from exc


async def get_principal(authorization: str = Header(default="")) -> Principal:
    if not authorization.startswith("Bearer "):
        raise AppError(ErrorCode.UNAUTHORIZED, "缺少凭证")
    payload = _decode(authorization.removeprefix("Bearer ").strip())
    try:
        return Principal(
            user_id=int(payload["sub"]),
            tenant_id=int(payload["tenant_id"]),
            roles=tuple(payload.get("roles", [])),
        )
    except (KeyError, ValueError) as exc:
        raise AppError(ErrorCode.UNAUTHORIZED, "凭证缺少必要声明") from exc


def require_roles(*roles: str):
    async def _checker(principal: Principal = Depends(get_principal)) -> Principal:
        if roles and not set(roles) & set(principal.roles):
            raise AppError(ErrorCode.FORBIDDEN, "无权限执行该操作")
        return principal

    return _checker


def require_permissions(*permissions: str):
    """按权限码鉴权：命中任意一个即放行，ADMIN 的通配符视为全部命中。"""

    async def _checker(principal: Principal = Depends(get_principal)) -> Principal:
        if permissions and not any(
            has_permission(principal.roles, permission) for permission in permissions
        ):
            raise AppError(ErrorCode.FORBIDDEN, "无权限执行该操作")
        return principal

    return _checker
