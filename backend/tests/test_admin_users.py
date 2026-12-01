"""系统管理（用户）接口测试：权限、CRUD、筛选与租户隔离。"""

import pytest
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.identity.models import SysUser
from fastapi.testclient import TestClient
from sqlalchemy import delete

TENANT = 990931
OTHER_TENANT = 990932


def _headers(role: str = "ADMIN", user_id: int = 1, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(SysUser).where(SysUser.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def clean_users():
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    yield
    await _purge(TENANT)
    await _purge(OTHER_TENANT)


def _create(client: TestClient, account: str, role: str, **extra) -> dict:
    payload = {
        "account": account,
        "password": "secret123",
        "name": extra.pop("name", account),
        "role": role,
        "status": 1,
        **extra,
    }
    response = client.post("/api/v1/admin/users", json=payload, headers=_headers())
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_admin_users_requires_admin(clean_users):
    client = TestClient(app)
    assert client.get("/api/v1/admin/users", headers=_headers("TEACHER")).status_code == 403
    assert client.get("/api/v1/admin/users", headers=_headers("STUDENT")).status_code == 403
    assert client.get("/api/v1/admin/users", headers=_headers("ADMIN")).status_code == 200


async def test_admin_users_crud_filters_and_reset(clean_users):
    client = TestClient(app)
    first = _create(client, "stu001", "STUDENT", name="张三", class_code="C2-1", grade_code="C2")
    _create(client, "stu002", "STUDENT", name="李四", class_code="C2-2", grade_code="C2")
    teacher = _create(client, "tea001", "TEACHER", name="王老师")

    duplicate = client.post(
        "/api/v1/admin/users",
        json={
            "account": "stu001",
            "password": "secret123",
            "name": "重复",
            "role": "STUDENT",
        },
        headers=_headers(),
    )
    assert duplicate.status_code == 409

    listing = client.get("/api/v1/admin/users", headers=_headers()).json()["data"]
    assert listing["total"] == 3

    students = client.get(
        "/api/v1/admin/users", params={"role": "STUDENT"}, headers=_headers()
    ).json()["data"]
    assert students["total"] == 2

    by_name = client.get(
        "/api/v1/admin/users", params={"keyword": "李四"}, headers=_headers()
    ).json()["data"]
    assert by_name["total"] == 1
    assert by_name["list"][0]["account"] == "stu002"

    by_class = client.get(
        "/api/v1/admin/users", params={"class_code": "C2-1"}, headers=_headers()
    ).json()["data"]
    assert by_class["total"] == 1
    assert by_class["list"][0]["id"] == first["id"]

    updated = client.put(
        f"/api/v1/admin/users/{first['id']}",
        json={"name": "张三丰", "class_code": "C2-3", "status": 0},
        headers=_headers(),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "张三丰"
    assert updated.json()["data"]["status"] == 0

    disabled = client.get("/api/v1/admin/users", params={"status": 0}, headers=_headers()).json()[
        "data"
    ]
    assert disabled["total"] == 1
    assert disabled["list"][0]["id"] == first["id"]

    reset = client.post(
        f"/api/v1/admin/users/{teacher['id']}/reset-password",
        json={"password": "newpass123"},
        headers=_headers(),
    )
    assert reset.status_code == 204, reset.text

    login = client.post(
        "/api/v1/auth/login",
        json={"account": "tea001", "password": "newpass123"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["data"]["user"]["role"] == "TEACHER"


async def test_admin_cannot_disable_self(clean_users):
    client = TestClient(app)
    admin = _create(client, "admin001", "ADMIN", name="管理员")
    response = client.put(
        f"/api/v1/admin/users/{admin['id']}",
        json={"status": 0},
        headers=_headers(user_id=admin["id"]),
    )
    assert response.status_code == 409
    assert response.json()["code"] == 40901


async def test_admin_users_tenant_isolated(clean_users):
    client = TestClient(app)
    user = _create(client, "stu100", "STUDENT")

    other = client.get("/api/v1/admin/users", headers=_headers(tenant_id=OTHER_TENANT)).json()[
        "data"
    ]
    assert other["total"] == 0

    assert (
        client.put(
            f"/api/v1/admin/users/{user['id']}",
            json={"name": "越权"},
            headers=_headers(tenant_id=OTHER_TENANT),
        ).status_code
        == 404
    )


async def test_admin_user_options(clean_users):
    client = TestClient(app)
    _create(client, "stu201", "STUDENT", grade_code="C2", class_code="C2-1")
    _create(client, "stu202", "STUDENT", grade_code="C3", class_code="C3-2")

    options = client.get("/api/v1/admin/users/options", headers=_headers()).json()["data"]
    assert options["roles"] == ["ADMIN", "TEACHER", "STUDENT"]
    assert options["grades"] == ["C2", "C3"]
    assert options["classes"] == ["C2-1", "C3-2"]
