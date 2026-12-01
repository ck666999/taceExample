"""管理指标总览测试：权限、租户隔离与聚合口径。"""

from decimal import Decimal

import pytest
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.exam.models import Exam, Paper
from app.modules.identity.models import SysUser
from app.modules.platform.models import AiCallLog
from app.modules.question.models import Question
from fastapi.testclient import TestClient
from sqlalchemy import delete

TENANT = 990901
OTHER_TENANT = 990902


def _headers(role: str, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=1, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        for model in (AiCallLog, Exam, Paper, Question, SysUser):
            await session.execute(delete(model).where(model.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def clean_metrics():
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    yield
    await _purge(TENANT)
    await _purge(OTHER_TENANT)


async def test_metrics_overview_requires_admin(clean_metrics):
    client = TestClient(app)

    assert (
        client.get("/api/v1/admin/metrics/overview", headers=_headers("STUDENT")).status_code == 403
    )
    assert (
        client.get("/api/v1/admin/metrics/overview", headers=_headers("TEACHER")).status_code == 403
    )

    response = client.get("/api/v1/admin/metrics/overview", headers=_headers("ADMIN"))
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data == {
        "active_users": 0,
        "questions_created": 0,
        "papers_created": 0,
        "exams_graded": 0,
        "avg_first_token_ms": 0,
        "cost_cny": 0,
    }


async def test_metrics_overview_aggregates_current_tenant(clean_metrics):
    async with SessionFactory() as session:
        session.add_all(
            [
                SysUser(
                    tenant_id=TENANT,
                    account="m1",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="甲",
                    role_code="STUDENT",
                    status=1,
                ),
                SysUser(
                    tenant_id=TENANT,
                    account="m2",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="乙",
                    role_code="STUDENT",
                    status=0,
                ),
                Question(
                    tenant_id=TENANT,
                    stem="题干",
                    answer="A",
                    grade_code="C2",
                    subject_code="MATH",
                    type_code="SINGLE",
                    source="MANUAL",
                ),
                Paper(
                    tenant_id=TENANT,
                    name="试卷",
                    grade_code="C2",
                    subject_code="MATH",
                ),
                Exam(tenant_id=TENANT, paper_id=1, name="已发布", status="GRADED"),
                Exam(tenant_id=TENANT, paper_id=1, name="未发布", status="FINISHED"),
                AiCallLog(
                    tenant_id=TENANT,
                    trace_id="t1",
                    scene="chat",
                    model="m",
                    latency_ms=1000,
                    cost_cny=Decimal("0.0100"),
                ),
                AiCallLog(
                    tenant_id=TENANT,
                    trace_id="t2",
                    scene="chat",
                    model="m",
                    latency_ms=2000,
                    cost_cny=Decimal("0.0200"),
                ),
                AiCallLog(
                    tenant_id=OTHER_TENANT,
                    trace_id="t3",
                    scene="chat",
                    model="m",
                    latency_ms=9000,
                    cost_cny=Decimal("9.0000"),
                ),
            ]
        )
        await session.commit()

    client = TestClient(app)
    data = client.get("/api/v1/admin/metrics/overview", headers=_headers("ADMIN")).json()["data"]
    assert data["active_users"] == 1
    assert data["questions_created"] == 1
    assert data["papers_created"] == 1
    assert data["exams_graded"] == 1
    assert data["avg_first_token_ms"] == 1500
    assert data["cost_cny"] == 0.03
