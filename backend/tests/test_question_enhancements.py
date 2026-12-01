"""M5 题库增强测试：知识点 CRUD、导出、统计、随机抽题。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_question_enhancements.py -q
"""

import uuid
from io import BytesIO

import pytest
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.exam.models import Exam, Paper, PaperQuestion
from app.modules.platform.models import AuditLog
from app.modules.question.models import (
    KnowledgePoint,
    Question,
    QuestionKnowledge,
    QuestionOption,
)
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import delete, select

TENANT = 990601
OTHER_TENANT = 990602


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(PaperQuestion).where(PaperQuestion.tenant_id == tenant_id))
        await session.execute(delete(Exam).where(Exam.tenant_id == tenant_id))
        await session.execute(delete(Paper).where(Paper.tenant_id == tenant_id))
        question_ids = select(Question.id).where(Question.tenant_id == tenant_id)
        await session.execute(
            delete(QuestionKnowledge).where(QuestionKnowledge.question_id.in_(question_ids))
        )
        await session.execute(
            delete(QuestionOption).where(QuestionOption.question_id.in_(question_ids))
        )
        await session.execute(delete(Question).where(Question.tenant_id == tenant_id))
        await session.execute(delete(KnowledgePoint).where(KnowledgePoint.tenant_id == tenant_id))
        await session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        await session.commit()


@pytest.fixture
async def clean_db():
    await _purge(TENANT)
    await _purge(OTHER_TENANT)
    try:
        yield
    finally:
        await _purge(TENANT)
        await _purge(OTHER_TENANT)


def _headers(tenant_id: int = TENANT, *, user_id: int = 21) -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=("TEACHER",))
    return {"Authorization": f"Bearer {token}"}


async def _make_question(
    *,
    tenant_id: int = TENANT,
    stem: str,
    subject: str = "MATH",
    grade: str = "C2",
    type_code: str = "SINGLE",
    difficulty: float = 0.5,
    lifecycle: str = "PUBLISHED",
    quality: str = "PASS",
    options: tuple[tuple[str, str, int], ...] = (),
    kp_id: int | None = None,
) -> int:
    async with SessionFactory() as session:
        question = Question(
            tenant_id=tenant_id,
            stem=stem,
            answer="B",
            grade_code=grade,
            subject_code=subject,
            type_code=type_code,
            difficulty=difficulty,
            source="MANUAL",
            quality_status=quality,
            lifecycle_status=lifecycle,
        )
        session.add(question)
        await session.flush()
        for index, (key, content, correct) in enumerate(options):
            session.add(
                QuestionOption(
                    question_id=question.id,
                    opt_key=key,
                    content=content,
                    is_correct=correct,
                    sort_no=index,
                )
            )
        if kp_id is not None:
            session.add(QuestionKnowledge(question_id=question.id, kp_id=kp_id))
        await session.commit()
        return question.id


def _create_kp(client: TestClient, code: str, name: str, **extra) -> dict:
    body = {"code": code, "name": name, "subject": "MATH", **extra}
    resp = client.post("/api/v1/knowledge-points", json=body, headers=_headers())
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


# ---- 知识点 ----


async def test_knowledge_point_crud_and_hierarchy(clean_db):
    client = TestClient(app)
    parent = _create_kp(client, "math-kp1", "数与式")
    assert parent["code"] == "MATH-KP1"
    assert parent["level"] == 1

    child = _create_kp(client, "math-kp1-1", "一元一次方程", parent_id=parent["id"])
    assert child["level"] == 2

    listing = client.get(
        "/api/v1/knowledge-points",
        params={"subject": "MATH"},
        headers=_headers(),
    ).json()["data"]
    assert len(listing) == 2

    roots = client.get(
        "/api/v1/knowledge-points",
        params={"root_only": True},
        headers=_headers(),
    ).json()["data"]
    assert [item["id"] for item in roots] == [parent["id"]]

    detail = client.get(f"/api/v1/knowledge-points/{child['id']}", headers=_headers()).json()[
        "data"
    ]
    assert detail["name"] == "一元一次方程"

    updated = client.put(
        f"/api/v1/knowledge-points/{child['id']}",
        json={"name": "一元一次方程（改）", "is_atomic": True},
        headers=_headers(),
    ).json()["data"]
    assert updated["name"] == "一元一次方程（改）"
    assert updated["is_atomic"] is True

    blocked = client.delete(f"/api/v1/knowledge-points/{parent['id']}", headers=_headers())
    assert blocked.status_code == 409

    assert (
        client.delete(f"/api/v1/knowledge-points/{child['id']}", headers=_headers()).status_code
        == 200
    )
    assert (
        client.delete(f"/api/v1/knowledge-points/{parent['id']}", headers=_headers()).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/knowledge-points/{parent['id']}", headers=_headers()).status_code
        == 404
    )


async def test_knowledge_point_validation(clean_db):
    client = TestClient(app)
    parent = _create_kp(client, "MATH-P", "父节点")
    child = _create_kp(client, "MATH-C", "子节点", parent_id=parent["id"])

    duplicate = client.post(
        "/api/v1/knowledge-points",
        json={"code": "MATH-P", "name": "重复", "subject": "MATH"},
        headers=_headers(),
    )
    assert duplicate.status_code == 409

    missing_parent = client.post(
        "/api/v1/knowledge-points",
        json={
            "code": "MATH-X",
            "name": "孤立",
            "subject": "MATH",
            "parent_id": 99999999,
        },
        headers=_headers(),
    )
    assert missing_parent.status_code == 400

    foreign = client.get(f"/api/v1/knowledge-points/{parent['id']}", headers=_headers(OTHER_TENANT))
    assert foreign.status_code == 404

    cycle = client.put(
        f"/api/v1/knowledge-points/{parent['id']}",
        json={"parent_id": child["id"]},
        headers=_headers(),
    )
    assert cycle.status_code == 400

    question_id = await _make_question(stem="引用知识点的题")
    referenced = await _create_standalone_kp(TENANT, "MATH-REF", "被引用")
    async with SessionFactory() as session:
        session.add(QuestionKnowledge(question_id=question_id, kp_id=referenced))
        await session.commit()

    in_use = client.delete(f"/api/v1/knowledge-points/{referenced}", headers=_headers())
    assert in_use.status_code == 409


async def _create_standalone_kp(tenant_id: int, code: str, name: str) -> int:
    async with SessionFactory() as session:
        point = KnowledgePoint(
            tenant_id=tenant_id,
            code=code,
            name=name,
            subject_code="MATH",
            level=1,
            is_atomic=1,
        )
        session.add(point)
        await session.commit()
        return point.id


# ---- 导出 ----


async def test_export_xlsx_filters_and_errors(clean_db):
    client = TestClient(app)
    kp_id = await _create_standalone_kp(TENANT, "MATH-EXP", "导出知识点")
    first = await _make_question(
        stem="导出题一",
        options=(("A", "选项 A", 0), ("B", "选项 B", 1)),
        kp_id=kp_id,
    )
    await _make_question(stem="导出题二", type_code="JUDGE")
    other_id = await _make_question(stem="他人题目", tenant_id=OTHER_TENANT)

    resp = client.get("/api/v1/questions/export", params={"format": "xlsx"}, headers=_headers())
    assert resp.status_code == 200, resp.text
    assert "spreadsheetml" in resp.headers["content-type"]
    workbook = load_workbook(BytesIO(resp.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    assert rows[0][:3] == ("id", "stem", "answer")
    assert len(rows) == 3
    exported = {row[0]: row for row in rows[1:]}
    assert other_id not in exported
    assert "B:选项 B*" in exported[first][11]
    assert str(kp_id) in str(exported[first][12])

    only_one = client.get(
        "/api/v1/questions/export",
        params={"format": "xlsx", "ids": first},
        headers=_headers(),
    )
    rows = list(
        load_workbook(BytesIO(only_one.content), read_only=True).active.iter_rows(values_only=True)
    )
    assert len(rows) == 2
    assert rows[1][0] == first

    other = client.get(
        "/api/v1/questions/export",
        params={"format": "xlsx"},
        headers=_headers(OTHER_TENANT),
    )
    rows = list(
        load_workbook(BytesIO(other.content), read_only=True).active.iter_rows(values_only=True)
    )
    assert len(rows) == 2
    assert rows[1][0] == other_id

    empty = client.get(
        "/api/v1/questions/export",
        params={"format": "xlsx", "subject": "PHY"},
        headers=_headers(),
    )
    assert (
        len(
            list(
                load_workbook(BytesIO(empty.content), read_only=True).active.iter_rows(
                    values_only=True
                )
            )
        )
        == 1
    )

    invalid = client.get("/api/v1/questions/export", params={"format": "csv"}, headers=_headers())
    assert invalid.status_code == 400


# ---- 随机抽题 ----


async def test_random_excludes_archived_and_filters_difficulty(clean_db):
    client = TestClient(app)
    published = await _make_question(stem="已发布", lifecycle="PUBLISHED")
    draft = await _make_question(stem="草稿", lifecycle="DRAFT")
    await _make_question(stem="已作废", lifecycle="ARCHIVED")

    for _ in range(12):
        resp = client.get(
            "/api/v1/questions/random",
            params={"subject": "MATH", "grade": "C2", "type": "SINGLE"},
            headers=_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["id"] in {published, draft}

    easy = await _make_question(stem="简单题", subject="PHY", grade="C3", difficulty=0.2)
    hard = await _make_question(stem="困难题", subject="PHY", grade="C3", difficulty=0.9)
    for _ in range(8):
        resp = client.get(
            "/api/v1/questions/random",
            params={
                "subject": "PHY",
                "grade": "C3",
                "type": "SINGLE",
                "min_difficulty": 0.7,
                "max_difficulty": 1,
            },
            headers=_headers(),
        )
        assert resp.json()["data"]["id"] == hard

    invalid = client.get(
        "/api/v1/questions/random",
        params={
            "subject": "PHY",
            "grade": "C3",
            "type": "SINGLE",
            "min_difficulty": 0.9,
            "max_difficulty": 0.1,
        },
        headers=_headers(),
    )
    assert invalid.status_code == 400

    missing = client.get(
        "/api/v1/questions/random",
        params={
            "subject": "PHY",
            "grade": "C3",
            "type": "SINGLE",
            "min_difficulty": 0.95,
            "max_difficulty": 1,
        },
        headers=_headers(),
    )
    assert missing.status_code == 404

    excluded = client.get(
        "/api/v1/questions/random",
        params={
            "subject": "PHY",
            "grade": "C3",
            "type": "SINGLE",
            "exclude_ids": [easy, hard],
        },
        headers=_headers(),
    )
    assert excluded.status_code == 404


async def test_random_kp_and_tenant_isolation(clean_db):
    client = TestClient(app)
    kp_id = await _create_standalone_kp(TENANT, "MATH-RND", "抽题知识点")
    tagged = await _make_question(stem="带知识点", kp_id=kp_id)
    await _make_question(stem="无知识点")

    for _ in range(5):
        resp = client.get(
            "/api/v1/questions/random",
            params={
                "subject": "MATH",
                "grade": "C2",
                "type": "SINGLE",
                "kp_ids": [kp_id],
            },
            headers=_headers(),
        )
        assert resp.json()["data"]["id"] == tagged

    other = await _make_question(stem="他人题目", tenant_id=OTHER_TENANT)
    for _ in range(3):
        resp = client.get(
            "/api/v1/questions/random",
            params={"subject": "MATH", "grade": "C2", "type": "SINGLE"},
            headers=_headers(OTHER_TENANT),
        )
        assert resp.json()["data"]["id"] == other


# ---- 统计 ----


async def test_question_stats(clean_db):
    client = TestClient(app)
    await _make_question(stem="统计1", lifecycle="PUBLISHED", quality="PASS", difficulty=0.2)
    await _make_question(
        stem="统计2",
        lifecycle="DRAFT",
        quality="PENDING",
        type_code="MULTI",
        difficulty=0.5,
    )
    await _make_question(
        stem="统计3",
        lifecycle="PUBLISHED",
        quality="REVIEWING",
        type_code="JUDGE",
        difficulty=0.9,
    )
    await _make_question(stem="统计4", lifecycle="ARCHIVED", quality="PASS", difficulty=0.5)
    await _make_question(stem="他人统计", tenant_id=OTHER_TENANT)

    stats = client.get("/api/v1/questions/stats", headers=_headers()).json()["data"]
    assert stats["total"] == 4
    assert stats["by_publish_status"] == {
        "PUBLISHED": 2,
        "DRAFT": 1,
        "ARCHIVED": 1,
    }
    assert stats["by_quality_status"] == {
        "PASS": 2,
        "PENDING": 1,
        "REVIEWING": 1,
    }
    assert stats["by_type"] == {"SINGLE": 2, "MULTI": 1, "JUDGE": 1}
    assert stats["by_difficulty"] == {"easy": 1, "medium": 2, "hard": 1}

    empty = client.get(
        "/api/v1/questions/stats", params={"subject": "PHY"}, headers=_headers()
    ).json()["data"]
    assert empty["total"] == 0


async def test_static_routes_not_shadowed(clean_db):
    client = TestClient(app)
    await _make_question(stem="路由回归")

    export = client.get("/api/v1/questions/export", params={"format": "xlsx"}, headers=_headers())
    assert export.status_code == 200
    stats = client.get("/api/v1/questions/stats", headers=_headers())
    assert stats.status_code == 200


# ---- M7：会话去重、引用保护与 Word 导出 ----


async def test_random_session_deduplicates_and_isolates_users(clean_db):
    client = TestClient(app)
    first = await _make_question(stem="会话抽题一")
    second = await _make_question(stem="会话抽题二")
    session_id = f"m7-random-{uuid.uuid4().hex}"
    params = {
        "subject": "MATH",
        "grade": "C2",
        "type": "SINGLE",
        "session_id": session_id,
    }

    drawn = []
    for _ in range(2):
        resp = client.get("/api/v1/questions/random", params=params, headers=_headers())
        assert resp.status_code == 200, resp.text
        drawn.append(resp.json()["data"]["id"])
    assert set(drawn) == {first, second}

    exhausted = client.get("/api/v1/questions/random", params=params, headers=_headers())
    assert exhausted.status_code == 404
    assert exhausted.json()["code"] == 40401

    another_session = client.get(
        "/api/v1/questions/random",
        params={**params, "session_id": f"m7-other-{uuid.uuid4().hex}"},
        headers=_headers(),
    )
    assert another_session.status_code == 200
    assert another_session.json()["data"]["id"] in {first, second}

    another_user = client.get(
        "/api/v1/questions/random", params=params, headers=_headers(user_id=22)
    )
    assert another_user.status_code == 200
    assert another_user.json()["data"]["id"] in {first, second}

    excluded_session = f"m7-exclude-{uuid.uuid4().hex}"
    excluded = client.get(
        "/api/v1/questions/random",
        params={
            **params,
            "session_id": excluded_session,
            "exclude_ids": [first],
        },
        headers=_headers(),
    )
    assert excluded.status_code == 200
    assert excluded.json()["data"]["id"] == second
    excluded_exhausted = client.get(
        "/api/v1/questions/random",
        params={
            **params,
            "session_id": excluded_session,
            "exclude_ids": [first],
        },
        headers=_headers(),
    )
    assert excluded_exhausted.status_code == 404


async def test_ongoing_exam_reference_blocks_delete_and_archive(clean_db):
    client = TestClient(app)
    question_id = await _make_question(stem="进行中考试引用题")
    async with SessionFactory() as session:
        paper = Paper(
            tenant_id=TENANT,
            name="M7 引用保护试卷",
            grade_code="C2",
            subject_code="MATH",
            total_score=5,
            question_count=1,
            status="PUBLISHED",
        )
        session.add(paper)
        await session.flush()
        exam = Exam(
            tenant_id=TENANT,
            paper_id=paper.id,
            name="M7 进行中考试",
            status="ONGOING",
            duration_minutes=60,
        )
        session.add(exam)
        await session.flush()
        session.add(
            PaperQuestion(
                tenant_id=TENANT,
                paper_id=paper.id,
                question_id=question_id,
                score=5,
                sort_no=1,
                snapshot={"stem": "进行中考试引用题"},
                snapshot_hash="0" * 64,
            )
        )
        await session.commit()
        exam_id = exam.id

    deleted = client.delete(f"/api/v1/questions/{question_id}", headers=_headers())
    assert deleted.status_code == 409
    assert deleted.json()["code"] == 40901
    archived = client.post(f"/api/v1/questions/{question_id}/archive", headers=_headers())
    assert archived.status_code == 409
    assert archived.json()["code"] == 40901

    async with SessionFactory() as session:
        exam = await session.get(Exam, exam_id)
        exam.status = "FINISHED"
        await session.commit()

    allowed_archive = client.post(f"/api/v1/questions/{question_id}/archive", headers=_headers())
    assert allowed_archive.status_code == 200, allowed_archive.text
    allowed_delete = client.delete(f"/api/v1/questions/{question_id}", headers=_headers())
    assert allowed_delete.status_code == 200, allowed_delete.text


async def test_other_tenant_ongoing_reference_does_not_block(clean_db):
    client = TestClient(app)
    question_id = await _make_question(stem="仅被他租户考试引用")
    async with SessionFactory() as session:
        paper = Paper(
            tenant_id=OTHER_TENANT,
            name="他租户试卷",
            grade_code="C2",
            subject_code="MATH",
            total_score=5,
            question_count=1,
            status="PUBLISHED",
        )
        session.add(paper)
        await session.flush()
        session.add(
            Exam(
                tenant_id=OTHER_TENANT,
                paper_id=paper.id,
                name="他租户进行中考试",
                status="ONGOING",
                duration_minutes=60,
            )
        )
        session.add(
            PaperQuestion(
                tenant_id=OTHER_TENANT,
                paper_id=paper.id,
                question_id=question_id,
                score=5,
                sort_no=1,
                snapshot={"stem": "仅被他租户考试引用"},
                snapshot_hash="1" * 64,
            )
        )
        await session.commit()

    resp = client.delete(f"/api/v1/questions/{question_id}", headers=_headers())
    assert resp.status_code == 200, resp.text


async def test_export_docx_is_readable_and_tenant_isolated(clean_db):
    client = TestClient(app)
    await _make_question(
        stem="M7 Word 导出本租户题",
        options=(("A", "本租户选项", 0), ("B", "正确选项", 1)),
    )
    await _make_question(stem="M7 Word 导出他租户题", tenant_id=OTHER_TENANT)

    resp = client.get("/api/v1/questions/export", params={"format": "docx"}, headers=_headers())

    assert resp.status_code == 200, resp.text
    assert "wordprocessingml" in resp.headers["content-type"]
    document = Document(BytesIO(resp.content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "M7 Word 导出本租户题" in text
    assert "本租户选项" in text
    assert "M7 Word 导出他租户题" not in text


async def test_publish_and_archive_write_audit(clean_db):
    client = TestClient(app)
    question_id = await _make_question(stem="审计留痕题", lifecycle="DRAFT", quality="PASS")

    published = client.post(f"/api/v1/questions/{question_id}/publish", headers=_headers())
    assert published.status_code == 200, published.text
    archived = client.post(f"/api/v1/questions/{question_id}/archive", headers=_headers())
    assert archived.status_code == 200, archived.text

    async with SessionFactory() as session:
        logs = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.tenant_id == TENANT,
                        AuditLog.target_id == question_id,
                        AuditLog.action.in_(["QUESTION_PUBLISH", "QUESTION_ARCHIVE"]),
                    )
                )
            )
            .scalars()
            .all()
        )
    actions = {log.action for log in logs}
    assert actions == {"QUESTION_PUBLISH", "QUESTION_ARCHIVE"}
    by_action = {log.action: log for log in logs}
    assert by_action["QUESTION_PUBLISH"].after_json["publish_status"] == "PUBLISHED"
    assert by_action["QUESTION_ARCHIVE"].after_json["publish_status"] == "ARCHIVED"
