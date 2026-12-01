"""权限模块：角色映射、/auth/me 权限集与 P0 接口越权拦截。"""

from types import SimpleNamespace

from app.core.permissions import has_permission, list_permissions, resolve_permissions
from app.core.security import create_access_token
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def _bearer(role: str, user_id: int = 11, tenant_id: int = 3) -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


def test_student_permissions_are_limited():
    assert resolve_permissions(["STUDENT"]) == {
        "exam:take",
        "score:self",
        "xoe:chat",
        "xoe:report",
        "notice:read",
    }
    assert has_permission(["STUDENT"], "question:write") is False


def test_admin_wildcard_expands_to_all_codes():
    permissions = list_permissions(["ADMIN"])
    assert "question:write" in permissions
    assert "admin:tenant" in permissions
    assert "*" not in permissions


def test_unknown_role_gets_nothing():
    assert resolve_permissions(["GUEST"]) == frozenset()
    assert has_permission(["GUEST"], "notice:read") is False


def test_student_cannot_write_questions():
    resp = client.post(
        "/api/v1/questions",
        json={
            "stem": "题目",
            "answer": "A",
            "grade": "C2",
            "subject": "MATH",
            "type": "SINGLE",
            "kp_ids": [],
        },
        headers=_bearer("STUDENT"),
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_student_cannot_publish_paper():
    resp = client.post("/api/v1/papers/1/publish", headers=_bearer("STUDENT"))
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_student_cannot_trigger_grading():
    resp = client.post("/api/v1/exams/1/grade", headers=_bearer("STUDENT"))
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_teacher_cannot_manage_users():
    resp = client.get("/api/v1/admin/users", headers=_bearer("TEACHER"))
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_student_cannot_read_other_student_report():
    resp = client.get(
        "/api/v1/reports/1/radar",
        params={"student_id": 999_999},
        headers=_bearer("STUDENT", user_id=9),
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301

    resp = client.get(
        "/api/v1/reports/1/heatmap",
        params={"student_id": 999_999},
        headers=_bearer("STUDENT", user_id=9),
    )
    assert resp.status_code == 403


def test_student_cannot_browse_teacher_readonly_data():
    headers = _bearer("STUDENT")
    for path in (
        "/api/v1/questions",
        "/api/v1/knowledge-points",
        "/api/v1/papers",
        "/api/v1/exams",
        "/api/v1/files",
        "/api/v1/tasks",
    ):
        resp = client.get(path, headers=headers)
        assert resp.status_code == 403, path
    # 通知读接口已授予学生：放行到业务层（测试库无该用户时为 401，但不再是 403）
    assert client.get("/api/v1/notices", headers=headers).status_code != 403


def test_student_report_self_passes_guard_and_checks_exam():
    resp = client.get("/api/v1/reports/987654321/radar", headers=_bearer("STUDENT", user_id=9))
    assert resp.status_code == 404
    assert resp.json()["code"] == 40401


def test_teacher_cannot_use_student_only_endpoints():
    assert client.get("/api/v1/exams/my", headers=_bearer("TEACHER")).status_code == 403
    assert client.get("/api/v1/exams/1/my-score", headers=_bearer("TEACHER")).status_code == 403


def test_student_cannot_access_feedback_queue():
    resp = client.get("/api/v1/xoe/feedbacks", headers=_bearer("STUDENT"))
    assert resp.status_code == 403
    assert resp.json()["code"] == 40301


def test_me_returns_permissions_for_student(monkeypatch):
    async def fake_resolve(session, tenant_id, user_id):
        return SimpleNamespace(id=9, name="学生", role_code="STUDENT", tenant_id=3)

    monkeypatch.setattr("app.modules.identity.router.resolve_current_user", fake_resolve)

    resp = client.get("/api/v1/auth/me", headers=_bearer("STUDENT", user_id=9))
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["permissions"] == [
        "exam:take",
        "notice:read",
        "score:self",
        "xoe:chat",
        "xoe:report",
    ]
