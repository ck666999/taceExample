"""角色 → 权限码静态映射。

一期不建权限表：角色由 JWT 携带，权限在本模块按角色计算。
后续迁移到 DB 时只需替换 resolve_permissions 的实现，调用方不变。
"""

from collections.abc import Iterable

WILDCARD = "*"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "STUDENT": frozenset(
        {
            "exam:take",
            "score:self",
            "xoe:chat",
            "xoe:report",
            "notice:read",
        }
    ),
    "TEACHER": frozenset(
        {
            "question:read",
            "question:write",
            "question:publish",
            "question:review",
            "question:generate",
            "kp:read",
            "kp:write",
            "paper:read",
            "paper:write",
            "paper:publish",
            "exam:read",
            "exam:write",
            "grading:run",
            "grading:read",
            "grading:review",
            "score:publish",
            "report:read",
            "report:export",
            "xoe:chat",
            "xoe:report",
            "xoe:feedback",
            "notice:read",
            "notice:write",
            "file:read",
            "file:write",
            "task:read",
            "task:retry",
        }
    ),
    "ADMIN": frozenset({WILDCARD}),
}

# 管理端专属权限码：ADMIN 用通配符覆盖，仍需显式列出以便展开成前端菜单权限
ADMIN_PERMISSIONS: frozenset[str] = frozenset({"admin:user", "admin:metrics", "admin:tenant"})

# 全部具体权限码（不含通配符），用于把 ADMIN 展开成前端可用的菜单权限
ALL_PERMISSIONS: frozenset[str] = frozenset().union(
    *(codes for codes in ROLE_PERMISSIONS.values() if WILDCARD not in codes),
    ADMIN_PERMISSIONS,
)


def resolve_permissions(roles: Iterable[str]) -> frozenset[str]:
    """合并角色权限，保留通配符；未定义角色不授予任何权限。"""
    granted: set[str] = set()
    for role in roles:
        granted |= ROLE_PERMISSIONS.get(role, frozenset())
    return frozenset(granted)


def has_permission(roles: Iterable[str], permission: str) -> bool:
    granted = resolve_permissions(roles)
    return WILDCARD in granted or permission in granted


def list_permissions(roles: Iterable[str]) -> list[str]:
    """返回具体权限码（通配符展开为全部），供 /auth/me 与前端菜单使用。"""
    granted = resolve_permissions(roles)
    if WILDCARD in granted:
        return sorted(ALL_PERMISSIONS)
    return sorted(granted)
