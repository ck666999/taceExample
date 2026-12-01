"""题目模块 M2 集成测试：写接口、导入、审核、发布/作废、AI 出题。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_questions.py -q
"""

import shutil
import tempfile
import uuid
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.core.config import settings
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.identity.models import SysFile
from app.modules.platform.models import AiTask, AuditLog
from app.modules.platform.storage import LocalStorage
from app.modules.question import generator, review_tasks
from app.modules.question.models import (
    KnowledgePoint,
    Question,
    QuestionKnowledge,
    QuestionOption,
)
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete, select

TENANT = 990201
OTHER_TENANT = 990202


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        question_ids = select(Question.id).where(Question.tenant_id == tenant_id)
        await session.execute(
            delete(QuestionOption).where(QuestionOption.question_id.in_(question_ids))
        )
        await session.execute(
            delete(QuestionKnowledge).where(QuestionKnowledge.question_id.in_(question_ids))
        )
        await session.execute(delete(Question).where(Question.tenant_id == tenant_id))
        await session.execute(delete(KnowledgePoint).where(KnowledgePoint.tenant_id == tenant_id))
        await session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        await session.execute(delete(AiTask).where(AiTask.tenant_id == tenant_id))
        await session.execute(delete(SysFile).where(SysFile.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def local_storage(monkeypatch):
    root = Path(tempfile.mkdtemp(prefix=".pytest-qimport-"))
    monkeypatch.setattr(
        "app.modules.platform.file_service.get_storage",
        lambda: LocalStorage(root),
    )
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
async def clean_db():
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    try:
        yield
    finally:
        await _purge(TENANT)
        await _purge(OTHER_TENANT)


def _headers(tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=21, tenant_id=tenant_id, roles=("TEACHER",))
    return {"Authorization": f"Bearer {token}"}


def _payload(**overrides) -> dict:
    base = {
        "stem": "解方程：3(x-2)=2x+1",
        "answer": "x=7",
        "analysis": "移项得 x=7",
        "grade": "C2",
        "subject": "MATH",
        "type": "CALC",
        "difficulty": 0.55,
        "kp_ids": [11],
    }
    base.update(overrides)
    return base


def _create(client: TestClient, payload: dict | None = None, *, headers: dict | None = None):
    return client.post(
        "/api/v1/questions",
        json=payload or _payload(),
        headers=headers or _headers(),
    )


async def _create_knowledge_point(name: str = "一元一次方程") -> int:
    async with SessionFactory() as session:
        point = KnowledgePoint(
            tenant_id=TENANT,
            code=f"M7-{uuid.uuid4().hex[:12]}",
            name=name,
            subject_code="MATH",
            level=1,
            is_atomic=1,
        )
        session.add(point)
        await session.commit()
        return point.id


IMPORT_HEADER = [
    "stem",
    "answer",
    "analysis",
    "grade",
    "subject",
    "type",
    "difficulty",
    "options",
    "kp_ids",
]


def _xlsx(rows: list[list], header: list[str] | None = None) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(header or IMPORT_HEADER)
    for row in rows:
        sheet.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


async def test_create_question_returns_contract_fields(clean_db):
    client = TestClient(app)
    resp = _create(client)

    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert data["id"] > 0
    assert data["publish_status"] == "DRAFT"
    assert data["quality_status"] == "PENDING"
    assert data["source"] == "MANUAL"
    assert data["kp_ids"] == [11]
    assert data["options"] == []


async def test_create_requires_knowledge_points(clean_db):
    client = TestClient(app)
    resp = _create(client, _payload(kp_ids=[]))

    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


async def test_create_rejects_duplicate_stem(clean_db):
    client = TestClient(app)
    assert _create(client).status_code == 201
    resp = _create(client)

    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


async def test_single_choice_answer_must_match_correct_option(clean_db):
    client = TestClient(app)
    payload = _payload(
        type="SINGLE",
        stem="若 2x+3=11，则 x 的值为（ ）",
        answer="B",
        options=[
            {"key": "A", "content": "4", "is_correct": True},
            {"key": "B", "content": "5"},
        ],
    )
    resp = _create(client, payload)

    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


async def test_create_is_idempotent_with_same_key(clean_db):
    client = TestClient(app)
    key = uuid.uuid4().hex
    payload = _payload(stem=f"幂等题 {uuid.uuid4().hex}")

    first = _create(client, payload, headers={**_headers(), "Idempotency-Key": key})
    second = _create(client, payload, headers={**_headers(), "Idempotency-Key": key})

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["data"]["id"] == second.json()["data"]["id"]


async def test_same_idempotency_key_with_different_payload_conflicts(clean_db):
    client = TestClient(app)
    key = uuid.uuid4().hex

    first = _create(
        client,
        _payload(stem=f"幂等题A {uuid.uuid4().hex}"),
        headers={**_headers(), "Idempotency-Key": key},
    )
    second = _create(
        client,
        _payload(stem=f"幂等题B {uuid.uuid4().hex}"),
        headers={**_headers(), "Idempotency-Key": key},
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == 40901


async def test_update_archives_old_version_and_creates_new(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    resp = client.put(
        f"/api/v1/questions/{created['id']}",
        json=_payload(stem=f"修改后的题干 {uuid.uuid4().hex}"),
        headers=_headers(),
    )

    assert resp.status_code == 200, resp.text
    new_id = resp.json()["data"]["id"]
    assert new_id != created["id"]

    old = client.get(f"/api/v1/questions/{created['id']}", headers=_headers())
    assert old.json()["data"]["publish_status"] == "ARCHIVED"


async def test_delete_hides_question(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    deleted = client.delete(f"/api/v1/questions/{created['id']}", headers=_headers())
    assert deleted.status_code == 200
    resp = client.get(f"/api/v1/questions/{created['id']}", headers=_headers())

    assert resp.status_code == 404
    assert resp.json()["code"] == 40401


async def test_questions_are_tenant_isolated(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    resp = client.get(f"/api/v1/questions/{created['id']}", headers=_headers(OTHER_TENANT))

    assert resp.status_code == 404


async def test_excel_import_reports_each_row(clean_db, local_storage):
    client = TestClient(app)
    suffix = uuid.uuid4().hex[:6]
    valid_stem = f"导入方程题 {suffix}"
    duplicate_stem = valid_stem
    choice_stem = f"导入单选题 {suffix}"
    rows = [
        [valid_stem, "x=4", "", "C2", "MATH", "CALC", 0.5, "", "11"],
        [f"缺答案 {suffix}", "", "", "C2", "MATH", "CALC", 0.5, "", "11"],
        [choice_stem, "A", "", "C2", "MATH", "SINGLE", 0.5, "A:4*|B:5", "11,12"],
        [duplicate_stem, "x=4", "", "C2", "MATH", "CALC", 0.5, "", "11"],
    ]
    resp = client.post(
        "/api/v1/questions/import",
        headers=_headers(),
        files={"file": ("题库.xlsx", _xlsx(rows), "application/vnd.ms-excel")},
        data={"mode": "EXCEL"},
    )

    assert resp.status_code == 202, resp.text
    task_id = resp.json()["data"]["task_id"]

    task = client.get(f"/api/v1/tasks/{task_id}", headers=_headers())
    assert task.status_code == 200
    task_data = task.json()["data"]
    assert task_data["status"] == "SUCCESS"
    report = task_data["result_json"]
    assert report["total"] == 4
    assert report["success"] == 2
    assert report["failed"] == 2
    assert {error["row"] for error in report["errors"]} == {3, 5}
    assert any(error["code"] == "MISSING_FIELD" for error in report["errors"])
    assert any(error["code"] == "DUPLICATE" for error in report["errors"])

    detail = client.get(
        "/api/v1/questions",
        headers=_headers(),
        params={"keyword": valid_stem, "page_size": 100},
    )
    imported = detail.json()["data"]["list"]
    assert len(imported) == 1
    assert imported[0]["source"] == "IMPORT"


async def test_excel_import_without_required_header_fails_task(clean_db, local_storage):
    client = TestClient(app)
    payload = _xlsx(
        [["只有题干"]],
        header=["stem", "answer"],
    )
    resp = client.post(
        "/api/v1/questions/import",
        headers=_headers(),
        files={"file": ("题库.xlsx", payload, "application/vnd.ms-excel")},
    )

    assert resp.status_code == 202
    task = client.get(f"/api/v1/tasks/{resp.json()['data']['task_id']}", headers=_headers()).json()[
        "data"
    ]
    assert task["status"] == "FAILED"
    assert "缺少表头" in task["error_msg"]


async def test_review_pass_updates_quality_status(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    resp = client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "PASS"},
        headers=_headers(),
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["quality_status"] == "PASS"


async def test_reject_requires_reason_and_writes_audit(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    missing = client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "REJECT"},
        headers=_headers(),
    )
    assert missing.status_code == 400
    assert missing.json()["code"] == 40001

    rejected = client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "REJECT", "reason": "解析与答案不一致"},
        headers=_headers(),
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["quality_status"] == "LOW"

    async with SessionFactory() as session:
        audits = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.tenant_id == TENANT,
                        AuditLog.target_id == created["id"],
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(audits) == 1
    assert audits[0].action == "QUESTION_REVIEW_REJECT"
    assert audits[0].after_json["reason"] == "解析与答案不一致"


async def test_review_rejects_illegal_state(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]
    client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "PASS"},
        headers=_headers(),
    )

    resp = client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "PASS"},
        headers=_headers(),
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


async def test_publish_requires_pass_then_succeeds(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    blocked = client.post(f"/api/v1/questions/{created['id']}/publish", headers=_headers())
    assert blocked.status_code == 409

    client.post(
        f"/api/v1/questions/{created['id']}/review-decision",
        json={"decision": "PASS"},
        headers=_headers(),
    )
    published = client.post(f"/api/v1/questions/{created['id']}/publish", headers=_headers())
    assert published.status_code == 200
    assert published.json()["data"]["publish_status"] == "PUBLISHED"


async def test_archive_sets_publish_status_and_rejects_repeat(clean_db):
    client = TestClient(app)
    created = _create(client).json()["data"]

    archived = client.post(f"/api/v1/questions/{created['id']}/archive", headers=_headers())
    assert archived.status_code == 200
    assert archived.json()["data"]["publish_status"] == "ARCHIVED"

    again = client.post(f"/api/v1/questions/{created['id']}/archive", headers=_headers())
    assert again.status_code == 409
    assert again.json()["code"] == 40901


async def test_generate_creates_questions_through_task(clean_db):
    client = TestClient(app)
    resp = client.post(
        "/api/v1/questions/generate",
        json={
            "grade": "C2",
            "subject": "MATH",
            "type": "CALC",
            "difficulty": 0.5,
            "kp_ids": [11],
            "count": 3,
        },
        headers=_headers(),
    )

    assert resp.status_code == 202, resp.text
    task_id = resp.json()["data"]["task_id"]
    task = client.get(f"/api/v1/tasks/{task_id}", headers=_headers()).json()["data"]
    assert task["status"] == "SUCCESS"
    assert task["result_json"]["created"] == 3

    questions = [
        client.get(f"/api/v1/questions/{qid}", headers=_headers()).json()["data"]
        for qid in task["result_json"]["question_ids"]
    ]
    assert all(item["source"] == "AI" for item in questions)
    assert all(item["quality_status"] == "PENDING" for item in questions)
    assert all(item["publish_status"] == "DRAFT" for item in questions)


async def test_generate_requires_knowledge_points(clean_db):
    client = TestClient(app)
    resp = client.post(
        "/api/v1/questions/generate",
        json={"grade": "C2", "subject": "MATH", "type": "CALC", "kp_ids": [], "count": 1},
        headers=_headers(),
    )

    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


async def test_generate_task_is_idempotent(clean_db):
    client = TestClient(app)
    key = uuid.uuid4().hex
    payload = {
        "grade": "C2",
        "subject": "MATH",
        "type": "FILL",
        "difficulty": 0.4,
        "kp_ids": [11],
        "count": 2,
    }
    headers = {**_headers(), "Idempotency-Key": key}

    first = client.post("/api/v1/questions/generate", json=payload, headers=headers)
    second = client.post("/api/v1/questions/generate", json=payload, headers=headers)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["data"]["task_id"] == second.json()["data"]["task_id"]

    async with SessionFactory() as session:
        tasks = (
            (await session.execute(select(AiTask).where(AiTask.tenant_id == TENANT)))
            .scalars()
            .all()
        )
    assert len(tasks) == 1
    assert tasks[0].result_json["created"] == 2


# ---- M7：AI 任务原子性、审题、解析与作答分析 ----


async def test_generate_rolls_back_partial_batch_on_second_failure(clean_db, monkeypatch):
    monkeypatch.setattr(settings, "model_base_url", "")
    original_create = generator.QuestionService.create
    calls = 0

    async def fail_second_create(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("第二题校验失败")
        return await original_create(self, *args, **kwargs)

    monkeypatch.setattr(generator.QuestionService, "create", fail_second_create)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/questions/generate",
        json={
            "grade": "C2",
            "subject": "MATH",
            "type": "CALC",
            "difficulty": 0.5,
            "kp_ids": [11],
            "count": 2,
        },
        headers=_headers(),
    )

    assert resp.status_code == 202, resp.text
    assert resp.json()["data"]["status"] == "FAILED"
    task_id = resp.json()["data"]["task_id"]
    task = client.get(f"/api/v1/tasks/{task_id}", headers=_headers()).json()["data"]
    assert task["status"] == "FAILED"
    assert "第二题校验失败" in task["error_msg"]
    assert calls == 2
    async with SessionFactory() as session:
        questions = (
            (await session.execute(select(Question).where(Question.tenant_id == TENANT)))
            .scalars()
            .all()
        )
    assert questions == []


async def test_ai_review_returns_structured_local_results(clean_db, monkeypatch):
    monkeypatch.setattr(settings, "model_base_url", "")
    client = TestClient(app)
    normal = _create(client).json()["data"]
    short = _create(
        client,
        _payload(stem="短", analysis=None),
    ).json()["data"]

    normal_resp = client.post(f"/api/v1/questions/{normal['id']}/review", headers=_headers())
    assert normal_resp.status_code == 202, normal_resp.text
    normal_task = client.get(
        f"/api/v1/tasks/{normal_resp.json()['data']['task_id']}", headers=_headers()
    ).json()["data"]
    assert normal_task["status"] == "SUCCESS"
    assert set(normal_task["result_json"]) == {
        "question_id",
        "quality_status",
        "mode",
        "issues",
    }
    assert normal_task["result_json"]["quality_status"] == "REVIEWING"
    assert normal_task["result_json"]["mode"] == "LOCAL_RULE"
    assert normal_task["result_json"]["issues"] == []

    short_resp = client.post(f"/api/v1/questions/{short['id']}/review", headers=_headers())
    short_task = client.get(
        f"/api/v1/tasks/{short_resp.json()['data']['task_id']}", headers=_headers()
    ).json()["data"]
    assert short_task["status"] == "SUCCESS"
    assert short_task["result_json"]["quality_status"] == "LOW"
    assert short_task["result_json"]["issues"][0]["category"] == "表述"
    assert short_task["result_json"]["issues"][0]["suggestion"]

    normal_detail = client.get(f"/api/v1/questions/{normal['id']}", headers=_headers()).json()[
        "data"
    ]
    short_detail = client.get(f"/api/v1/questions/{short['id']}", headers=_headers()).json()["data"]
    assert normal_detail["quality_status"] == "REVIEWING"
    assert short_detail["quality_status"] == "LOW"


async def test_analysis_generation_writes_result_and_rejects_existing(clean_db, monkeypatch):
    monkeypatch.setattr(settings, "model_base_url", "")
    client = TestClient(app)
    kp_id = await _create_knowledge_point("M7 解析知识点")
    created = _create(
        client,
        _payload(
            stem=f"待生成解析题 {uuid.uuid4().hex}",
            analysis=None,
            kp_ids=[kp_id],
        ),
    ).json()["data"]

    resp = client.post(f"/api/v1/questions/{created['id']}/analysis", headers=_headers())
    assert resp.status_code == 202, resp.text
    task = client.get(f"/api/v1/tasks/{resp.json()['data']['task_id']}", headers=_headers()).json()[
        "data"
    ]
    assert task["status"] == "SUCCESS"
    analysis = task["result_json"]["analysis"]
    assert analysis.startswith("【本地规则解析】")
    assert "M7 解析知识点" in analysis

    detail = client.get(f"/api/v1/questions/{created['id']}", headers=_headers()).json()["data"]
    assert detail["analysis"] == analysis
    duplicate = client.post(f"/api/v1/questions/{created['id']}/analysis", headers=_headers())
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == 40901


async def test_invalid_model_analysis_fails_task_without_writing_question(clean_db, monkeypatch):
    class InvalidGateway:
        async def chat(self, *_args, **_kwargs):
            return SimpleNamespace(text="not-json")

    monkeypatch.setattr(settings, "model_base_url", "http://model.local")
    monkeypatch.setattr(review_tasks, "_gateway", lambda: InvalidGateway())
    client = TestClient(app)
    created = _create(
        client,
        _payload(stem=f"非法模型输出题 {uuid.uuid4().hex}", analysis=None),
    ).json()["data"]

    resp = client.post(f"/api/v1/questions/{created['id']}/analysis", headers=_headers())
    assert resp.status_code == 202, resp.text
    task = client.get(f"/api/v1/tasks/{resp.json()['data']['task_id']}", headers=_headers()).json()[
        "data"
    ]
    assert task["status"] == "FAILED"
    assert "模型输出不含 JSON 对象" in task["error_msg"]
    detail = client.get(f"/api/v1/questions/{created['id']}", headers=_headers()).json()["data"]
    assert detail["analysis"] is None


async def test_answer_analysis_covers_objective_subjective_and_tenant(clean_db):
    client = TestClient(app)
    kp_id = await _create_knowledge_point("M7 作答分析知识点")
    single = _create(
        client,
        _payload(
            stem=f"作答分析单选题 {uuid.uuid4().hex}",
            answer="B",
            analysis="先排除 A，再选择 B。",
            type="SINGLE",
            kp_ids=[kp_id],
            options=[
                {"key": "A", "content": "错误项"},
                {"key": "B", "content": "正确项", "is_correct": True},
            ],
        ),
    ).json()["data"]

    correct = client.post(
        f"/api/v1/questions/{single['id']}/answer-analysis",
        json={"answer": "B"},
        headers=_headers(),
    )
    assert correct.status_code == 200, correct.text
    correct_data = correct.json()["data"]
    assert correct_data["correct"] is True
    assert correct_data["knowledge_points"] == ["M7 作答分析知识点"]
    assert correct_data["error_type"] is None
    assert correct_data["better_solution"] == "先排除 A，再选择 B。"
    assert correct_data["next_steps"]

    wrong = client.post(
        f"/api/v1/questions/{single['id']}/answer-analysis",
        json={"answer": "A"},
        headers=_headers(),
    ).json()["data"]
    assert wrong["correct"] is False
    assert "参考答案不一致" in wrong["error_type"]
    assert "复习M7 作答分析知识点" in wrong["next_steps"]

    subjective = _create(
        client,
        _payload(stem=f"作答分析主观题 {uuid.uuid4().hex}", kp_ids=[kp_id]),
    ).json()["data"]
    subjective_data = client.post(
        f"/api/v1/questions/{subjective['id']}/answer-analysis",
        json={"answer": "x=7"},
        headers=_headers(),
    ).json()["data"]
    assert subjective_data["correct"] is None
    assert "主观题" in subjective_data["error_type"]
    assert subjective_data["next_steps"]

    foreign = client.post(
        f"/api/v1/questions/{single['id']}/answer-analysis",
        json={"answer": "B"},
        headers=_headers(OTHER_TENANT),
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == 40401
