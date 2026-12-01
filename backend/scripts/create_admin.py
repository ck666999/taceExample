"""创建或重置租户管理员账号。

用法（在 backend 目录或容器内执行）：
    python scripts/create_admin.py --account admin --password 'Admin@12345'
    EJQW_ADMIN_PASSWORD='Admin@12345' python scripts/create_admin.py --account admin
"""

from __future__ import annotations

import argparse
import asyncio
import os

from sqlalchemy import select

from app.core.security import hash_password
from app.infrastructure.db.session import SessionFactory
from app.modules.identity.models import SysTenant, SysUser


async def _run(args: argparse.Namespace) -> None:
    async with SessionFactory() as session:
        tenant = (
            await session.execute(
                select(SysTenant).where(
                    SysTenant.code == args.tenant, SysTenant.deleted == 0
                )
            )
        ).scalars().first()
        if tenant is None:
            tenant = SysTenant(
                code=args.tenant,
                name=args.tenant_name,
                stage="PILOT",
                status=1,
            )
            session.add(tenant)
            await session.flush()

        user = (
            await session.execute(
                select(SysUser).where(
                    SysUser.tenant_id == tenant.id,
                    SysUser.account == args.account,
                    SysUser.deleted == 0,
                )
            )
        ).scalars().first()
        if user is None:
            user = SysUser(
                tenant_id=tenant.id,
                account=args.account,
                password_hash=hash_password(args.password),
                name=args.name,
                role_code="ADMIN",
                status=1,
            )
            session.add(user)
            action = "created"
        else:
            user.password_hash = hash_password(args.password)
            user.name = args.name
            user.role_code = "ADMIN"
            user.status = 1
            action = "reset"

        await session.commit()
        print(
            f"admin {action}: tenant={tenant.code} account={args.account} id={user.id}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="创建或重置租户管理员账号")
    parser.add_argument("--tenant", default="ejqw", help="租户编码")
    parser.add_argument("--tenant-name", default="E教千问", help="租户名称（新建时使用）")
    parser.add_argument("--account", default="admin", help="管理员账号")
    parser.add_argument(
        "--password",
        default=os.getenv("EJQW_ADMIN_PASSWORD", ""),
        help="密码（也可用 EJQW_ADMIN_PASSWORD）",
    )
    parser.add_argument("--name", default="系统管理员", help="显示名称")
    args = parser.parse_args()
    if len(args.password) < 6:
        parser.error("密码至少 6 位，可通过 --password 或 EJQW_ADMIN_PASSWORD 提供")
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
