"""异步任务集成测试：直接连接本地 MySQL。

运行方式（需先启动容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_tasks.py -q
"""

import pytest
from app.core.errors import AppError, ErrorCode
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.platform import task_service
from app.modules.platform.models import AiTask
from fastapi.testclient import TestClient
from sqlalchemy import func, select

TENANT = 990001
OTHER_TENANT = 990002


@pytest.fixture
async def session():
    async with SessionFactory() as db:
        await task_service.purge_tasks(db, TENANT)
        await task_service.purge_tasks(db, OTHER_TENANT)
        try:
            yield db
        finally:
            await task_service.purge_tasks(db, TENANT)
            await task_service.purge_tasks(db, OTHER_TENANT)


async def test_create_task_is_idempotent(session):
    first = await task_service.create_task(
        session, tenant_id=TENANT, biz_type="QUESTION_GENERATE", biz_key="k-001"
    )
    second = await task_service.create_task(
        session, tenant_id=TENANT, biz_type="QUESTION_GENERATE", biz_key="k-001"
    )

    assert first.id == second.id
    total = (
        await session.execute(
            select(func.count()).select_from(AiTask).where(AiTask.tenant_id == TENANT)
        )
    ).scalar_one()
    assert total == 1


async def test_list_tasks_is_tenant_isolated(session):
    await task_service.create_task(session, tenant_id=TENANT, biz_type="IMPORT", biz_key="a-1")
    await task_service.create_task(session, tenant_id=TENANT, biz_type="IMPORT", biz_key="a-2")
    await task_service.create_task(
        session, tenant_id=OTHER_TENANT, biz_type="IMPORT", biz_key="b-1"
    )

    items, total = await task_service.list_tasks(session, tenant_id=TENANT)
    assert total == 2
    assert all(item.tenant_id == TENANT for item in items)

    filtered, filtered_total = await task_service.list_tasks(
        session, tenant_id=TENANT, status="SUCCESS"
    )
    assert filtered == []
    assert filtered_total == 0


async def test_retry_failed_task_resets_state(session):
    task = await task_service.create_task(
        session, tenant_id=TENANT, biz_type="GRADE", biz_key="g-1"
    )
    task.status = "FAILED"
    task.error_msg = "upstream timeout"
    await session.commit()

    retried = await task_service.retry_task(session, TENANT, task.id)
    assert retried.status == "PENDING"
    assert retried.error_msg is None
    assert retried.retry_cnt == 1
    assert retried.started_at is None and retried.finished_at is None


async def test_retry_success_task_is_conflict(session):
    task = await task_service.create_task(
        session, tenant_id=TENANT, biz_type="GRADE", biz_key="g-2"
    )
    task.status = "SUCCESS"
    await session.commit()

    with pytest.raises(AppError) as exc:
        await task_service.retry_task(session, TENANT, task.id)
    assert exc.value.code == ErrorCode.CONFLICT


async def test_get_missing_task_is_not_found(session):
    with pytest.raises(AppError) as exc:
        await task_service.get_task(session, TENANT, 123456789)
    assert exc.value.code == ErrorCode.NOT_FOUND


async def test_http_task_list_checks_tenant(session):
    task = await task_service.create_task(
        session, tenant_id=TENANT, biz_type="QUESTION_GENERATE", biz_key="http-1"
    )

    client = TestClient(app)
    token = create_access_token(user_id=1, tenant_id=TENANT, roles=("TEACHER",))
    resp = client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["total"] == 1
    assert body["data"]["list"][0]["id"] == task.id

    other_token = create_access_token(user_id=2, tenant_id=OTHER_TENANT, roles=("TEACHER",))
    other_resp = client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {other_token}"})
    assert other_resp.status_code == 200
    assert other_resp.json()["data"]["total"] == 0
