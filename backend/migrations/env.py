"""Alembic 异步环境：URL 统一取自 Settings，避免迁移与运行环境不一致。"""

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.infrastructure.db.base import Base
import app.modules.exam.models  # noqa: F401
import app.modules.grading.models  # noqa: F401
import app.modules.identity.models  # noqa: F401
import app.modules.memory.models  # noqa: F401
import app.modules.notice.models  # noqa: F401
import app.modules.platform.models  # noqa: F401
import app.modules.question.models  # noqa: F401
import app.modules.tutor.models  # noqa: F401

from app.infrastructure.db.comments import apply_table_comments

apply_table_comments()

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = Base.metadata


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        # MySQL 会改写默认值表达式（CURRENT_TIMESTAMP(3) 等），开启会产生误报
        compare_server_default=False,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
