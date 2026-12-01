"""鉴权相关测试：密码散列、令牌、登录路由、未授权访问。"""

from types import SimpleNamespace

import jwt
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_password_hash_roundtrip():
    stored = hash_password("Demo@1234")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("Demo@1234", stored) is True
    assert verify_password("wrong-password", stored) is False


def test_password_hash_is_salted():
    assert hash_password("same-password") != hash_password("same-password")


def test_password_verify_rejects_malformed_hash():
    assert verify_password("x", "not-a-valid-format") is False


def test_access_token_contains_required_claims():
    token = create_access_token(user_id=7, tenant_id=2, roles=("TEACHER",))
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    assert payload["sub"] == "7"
    assert payload["tenant_id"] == 2
    assert payload["roles"] == ["TEACHER"]
    assert payload["exp"] > payload["iat"]


def test_login_success(monkeypatch):
    async def fake_authenticate(session, account, password):
        assert account == "teacher.li"
        assert password == "Demo@1234"
        return (
            SimpleNamespace(id=11, name="李老师", role_code="TEACHER", tenant_id=3),
            "signed-token",
        )

    monkeypatch.setattr("app.modules.identity.router.authenticate", fake_authenticate)

    resp = client.post(
        "/api/v1/auth/login",
        json={"account": "teacher.li", "password": "Demo@1234"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["access_token"] == "signed-token"
    assert body["data"]["token_type"] == "Bearer"
    user = body["data"]["user"]
    assert user["id"] == 11
    assert user["name"] == "李老师"
    assert user["role"] == "TEACHER"
    assert user["tenant_id"] == 3
    assert "question:write" in user["permissions"]
    assert "exam:take" not in user["permissions"]


def test_login_rejects_empty_payload():
    resp = client.post("/api/v1/auth/login", json={"account": "", "password": ""})
    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


def test_login_rejects_bad_credentials(monkeypatch):
    from app.core.errors import AppError, ErrorCode

    async def fake_authenticate(session, account, password):
        raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")

    monkeypatch.setattr("app.modules.identity.router.authenticate", fake_authenticate)

    resp = client.post(
        "/api/v1/auth/login",
        json={"account": "nobody", "password": "bad"},
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == 40101


def test_protected_endpoint_requires_token():
    resp = client.get("/api/v1/questions")
    assert resp.status_code == 401
    assert resp.json()["code"] == 40101


def test_protected_endpoint_rejects_invalid_token():
    resp = client.get("/api/v1/questions", headers={"Authorization": "Bearer not-a-token"})
    assert resp.status_code == 401
    assert resp.json()["code"] == 40101


def _bearer(user_id: int = 11, tenant_id: int = 3, role: str = "TEACHER") -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_current_user(monkeypatch):
    async def fake_resolve(session, tenant_id, user_id):
        assert (tenant_id, user_id) == (3, 11)
        return SimpleNamespace(id=11, name="李老师", role_code="TEACHER", tenant_id=3)

    monkeypatch.setattr("app.modules.identity.router.resolve_current_user", fake_resolve)

    resp = client.get("/api/v1/auth/me", headers=_bearer())
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["id"] == 11
    assert data["name"] == "李老师"
    assert data["role"] == "TEACHER"
    assert data["tenant_id"] == 3
    assert "grading:review" in data["permissions"]
    assert "admin:user" not in data["permissions"]


def test_me_requires_token():
    assert client.get("/api/v1/auth/me").status_code == 401


def test_refresh_reissues_token(monkeypatch):
    async def fake_reissue(session, tenant_id, user_id):
        assert (tenant_id, user_id) == (3, 11)
        return (
            SimpleNamespace(id=11, name="李老师", role_code="TEACHER", tenant_id=3),
            "refreshed-token",
        )

    monkeypatch.setattr("app.modules.identity.router.reissue_token", fake_reissue)

    resp = client.post("/api/v1/auth/refresh", headers=_bearer())
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["access_token"] == "refreshed-token"
    assert body["user"]["role"] == "TEACHER"


def test_refresh_requires_token():
    assert client.post("/api/v1/auth/refresh").status_code == 401
