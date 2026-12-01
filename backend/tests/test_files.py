"""文件上传与下载集成测试：本地存储 + MySQL 元数据。"""

import shutil
import tempfile
from pathlib import Path

import pytest
from app.core.config import settings
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.identity.models import SysFile
from app.modules.platform.storage import LocalStorage
from fastapi.testclient import TestClient
from sqlalchemy import delete

TENANT = 990101
OTHER_TENANT = 990102


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(SysFile).where(SysFile.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def local_storage(monkeypatch):
    root = Path(tempfile.mkdtemp(prefix=".pytest-files-"))
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    monkeypatch.setattr(
        "app.modules.platform.file_service.get_storage",
        lambda: LocalStorage(root),
    )
    try:
        yield root
    finally:
        await _purge(TENANT)
        await _purge(OTHER_TENANT)
        shutil.rmtree(root, ignore_errors=True)


def _token(tenant_id: int) -> str:
    return create_access_token(user_id=9, tenant_id=tenant_id, roles=("TEACHER",))


def _headers(tenant_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(tenant_id)}"}


def _headers_with_role(tenant_id: int, role: str) -> dict[str, str]:
    token = create_access_token(user_id=9, tenant_id=tenant_id, roles=(role,))
    return {"Authorization": f"Bearer {token}"}


async def test_upload_and_download(local_storage):
    client = TestClient(app)
    content = b"%PDF-1.4 demo content"
    resp = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("讲义.pdf", content, "application/pdf")},
        data={"biz_type": "LESSON_PLAN"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()["data"]
    assert body["name"] == "讲义.pdf"
    assert body["size"] == len(content)
    assert body["url"] == f"/api/v1/files/{body['file_id']}/download"

    download = client.get(body["url"], headers=_headers(TENANT))
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["content-type"].startswith("application/pdf")


async def test_download_is_tenant_isolated(local_storage):
    client = TestClient(app)
    resp = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("a.csv", b"a,b\n1,2\n", "text/csv")},
        data={"biz_type": "IMPORT"},
    )
    file_id = resp.json()["data"]["file_id"]

    forbidden = client.get(f"/api/v1/files/{file_id}/download", headers=_headers(OTHER_TENANT))
    assert forbidden.status_code == 404
    assert forbidden.json()["code"] == 40401


async def test_reject_unsupported_extension(local_storage):
    client = TestClient(app)
    resp = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


async def test_reject_oversized_file(local_storage, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_bytes", 4)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("a.pdf", b"12345", "application/pdf")},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


async def test_list_filter_detail_and_delete(local_storage):
    client = TestClient(app)
    pdf = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("讲义.pdf", b"%PDF-1.4 lesson", "application/pdf")},
        data={"biz_type": "LESSON_PLAN"},
    ).json()["data"]
    csv = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("名单.csv", b"a,b\n1,2\n", "text/csv")},
        data={"biz_type": "IMPORT"},
    ).json()["data"]

    listing = client.get("/api/v1/files", headers=_headers(TENANT)).json()["data"]
    assert listing["total"] == 2
    assert listing["list"][0]["file_id"] == csv["file_id"]

    filtered = client.get(
        "/api/v1/files", params={"biz_type": "IMPORT"}, headers=_headers(TENANT)
    ).json()["data"]
    assert filtered["total"] == 1
    assert filtered["list"][0]["file_id"] == csv["file_id"]

    searched = client.get(
        "/api/v1/files", params={"keyword": "讲义"}, headers=_headers(TENANT)
    ).json()["data"]
    assert searched["total"] == 1
    assert searched["list"][0]["name"] == "讲义.pdf"

    detail = client.get(f"/api/v1/files/{pdf['file_id']}", headers=_headers(TENANT)).json()["data"]
    assert detail["biz_type"] == "LESSON_PLAN"
    assert detail["size"] == len(b"%PDF-1.4 lesson")
    assert detail["created_at"]

    deleted = client.delete(f"/api/v1/files/{pdf['file_id']}", headers=_headers(TENANT))
    assert deleted.status_code == 204, deleted.text
    assert (
        client.get(f"/api/v1/files/{pdf['file_id']}", headers=_headers(TENANT)).status_code == 404
    )
    assert (
        client.get(f"/api/v1/files/{pdf['file_id']}/download", headers=_headers(TENANT)).status_code
        == 404
    )
    assert client.get("/api/v1/files", headers=_headers(TENANT)).json()["data"]["total"] == 1


async def test_file_list_and_detail_are_tenant_isolated(local_storage):
    client = TestClient(app)
    uploaded = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("a.csv", b"a,b\n1,2\n", "text/csv")},
    ).json()["data"]

    other_list = client.get("/api/v1/files", headers=_headers(OTHER_TENANT)).json()["data"]
    assert other_list["total"] == 0
    assert (
        client.get(
            f"/api/v1/files/{uploaded['file_id']}", headers=_headers(OTHER_TENANT)
        ).status_code
        == 404
    )


async def test_delete_file_requires_teacher_role(local_storage):
    client = TestClient(app)
    uploaded = client.post(
        "/api/v1/files",
        headers=_headers(TENANT),
        files={"file": ("a.csv", b"a,b\n1,2\n", "text/csv")},
    ).json()["data"]

    denied = client.delete(
        f"/api/v1/files/{uploaded['file_id']}",
        headers=_headers_with_role(TENANT, "STUDENT"),
    )
    assert denied.status_code == 403
    assert (
        client.get(f"/api/v1/files/{uploaded['file_id']}", headers=_headers(TENANT)).status_code
        == 200
    )
