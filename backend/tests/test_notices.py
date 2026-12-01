"""通知中心测试：范围可见性、已读、撤回、权限与租户隔离。"""

import pytest
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.identity.models import SysUser
from app.modules.notice.models import Notice, NoticeRead
from fastapi.testclient import TestClient
from sqlalchemy import delete

TENANT = 990951
OTHER_TENANT = 990952
TEACHER_ID = 8801
ADMIN_ID = 8802
STUDENT_A = 8803
STUDENT_B = 8804
STUDENT_OTHER = 8805


def _headers(user_id: int, role: str, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(NoticeRead).where(NoticeRead.tenant_id == tenant_id))
        await session.execute(delete(Notice).where(Notice.tenant_id == tenant_id))
        await session.execute(delete(SysUser).where(SysUser.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def clean_notices():
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    async with SessionFactory() as session:
        session.add_all(
            [
                SysUser(
                    id=TEACHER_ID,
                    tenant_id=TENANT,
                    account="t8801",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="张老师",
                    role_code="TEACHER",
                    status=1,
                ),
                SysUser(
                    id=STUDENT_A,
                    tenant_id=TENANT,
                    account="s8803",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="学生A",
                    role_code="STUDENT",
                    grade_code="C2",
                    class_code="C2-1",
                    status=1,
                ),
                SysUser(
                    id=STUDENT_B,
                    tenant_id=TENANT,
                    account="s8804",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="学生B",
                    role_code="STUDENT",
                    grade_code="C3",
                    class_code="C3-1",
                    status=1,
                ),
                SysUser(
                    id=STUDENT_OTHER,
                    tenant_id=OTHER_TENANT,
                    account="s8805",
                    password_hash="x",  # noqa: S106 - 测试占位值
                    name="外租户学生",
                    role_code="STUDENT",
                    grade_code="C2",
                    class_code="C2-1",
                    status=1,
                ),
            ]
        )
        await session.commit()
    yield
    await _purge(TENANT)
    await _purge(OTHER_TENANT)


def _create(client: TestClient, **payload) -> dict:
    body = {"title": "通知", "content": "内容", "scope": "ALL", **payload}
    response = client.post("/api/v1/notices", json=body, headers=_headers(TEACHER_ID, "TEACHER"))
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_notice_scope_visibility_and_read(clean_notices):
    client = TestClient(app)
    all_notice = _create(client, title="全校通知")
    grade_notice = _create(client, title="年级通知", scope="GRADE", grade_code="C2")
    class_notice = _create(
        client, title="班级通知", scope="CLASS", grade_code="C2", class_code="C2-1"
    )

    student_a = _headers(STUDENT_A, "STUDENT")
    listing = client.get("/api/v1/notices", headers=student_a).json()["data"]
    assert listing["total"] == 3
    assert {row["id"] for row in listing["list"]} == {
        all_notice["id"],
        grade_notice["id"],
        class_notice["id"],
    }
    assert all(row["is_read"] is False for row in listing["list"])
    assert client.get("/api/v1/notices/unread-count", headers=student_a).json()["data"] == {
        "count": 3
    }

    student_b = _headers(STUDENT_B, "STUDENT")
    other_grade = client.get("/api/v1/notices", headers=student_b).json()["data"]
    assert other_grade["total"] == 1
    assert other_grade["list"][0]["id"] == all_notice["id"]

    read = client.post(f"/api/v1/notices/{grade_notice['id']}/read", headers=student_a)
    assert read.status_code == 200, read.text
    assert read.json()["data"]["count"] == 2

    after = client.get("/api/v1/notices", headers=student_a).json()["data"]
    read_row = next(row for row in after["list"] if row["id"] == grade_notice["id"])
    assert read_row["is_read"] is True

    teacher_view = client.get("/api/v1/notices", headers=_headers(TEACHER_ID, "TEACHER")).json()[
        "data"
    ]
    grade_row = next(row for row in teacher_view["list"] if row["id"] == grade_notice["id"])
    assert grade_row["read_count"] == 1
    assert grade_row["publisher_name"] == "张老师"


async def test_notice_withdraw_hides_from_student(clean_notices):
    client = TestClient(app)
    notice = _create(client, title="待撤回")

    student = _headers(STUDENT_A, "STUDENT")
    assert client.get("/api/v1/notices", headers=student).json()["data"]["total"] == 1

    withdrawn = client.post(
        f"/api/v1/notices/{notice['id']}/withdraw",
        headers=_headers(TEACHER_ID, "TEACHER"),
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["data"]["status"] == "WITHDRAWN"

    assert client.get("/api/v1/notices", headers=student).json()["data"]["total"] == 0
    assert client.get(f"/api/v1/notices/{notice['id']}", headers=student).status_code == 404

    teacher_view = client.get(
        "/api/v1/notices",
        params={"status": "WITHDRAWN"},
        headers=_headers(TEACHER_ID, "TEACHER"),
    ).json()["data"]
    assert teacher_view["total"] == 1


async def test_notice_permissions_and_scope_validation(clean_notices):
    client = TestClient(app)
    notice = _create(client, title="教师A的通知")

    denied = client.post(
        "/api/v1/notices",
        json={"title": "学生发", "content": "x", "scope": "ALL"},
        headers=_headers(STUDENT_A, "STUDENT"),
    )
    assert denied.status_code == 403

    other_teacher = client.put(
        f"/api/v1/notices/{notice['id']}",
        json={"title": "越权修改"},
        headers=_headers(9901, "TEACHER"),
    )
    assert other_teacher.status_code == 403

    admin_edit = client.put(
        f"/api/v1/notices/{notice['id']}",
        json={"title": "管理员修改"},
        headers=_headers(ADMIN_ID, "ADMIN"),
    )
    assert admin_edit.status_code == 200, admin_edit.text
    assert admin_edit.json()["data"]["title"] == "管理员修改"

    invalid = client.post(
        "/api/v1/notices",
        json={"title": "缺年级", "content": "x", "scope": "GRADE"},
        headers=_headers(TEACHER_ID, "TEACHER"),
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == 40001


async def test_notice_tenant_isolation(clean_notices):
    client = TestClient(app)
    _create(client, title="本租户通知")

    other_teacher = client.get(
        "/api/v1/notices", headers=_headers(TEACHER_ID, "TEACHER", OTHER_TENANT)
    ).json()["data"]
    assert other_teacher["total"] == 0

    other_student = client.get(
        "/api/v1/notices", headers=_headers(STUDENT_OTHER, "STUDENT", OTHER_TENANT)
    ).json()["data"]
    assert other_student["total"] == 0
