"""M3 试卷与考试集成测试：组卷、校验、发布、考试、名单、取卷、提交。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_exams.py -q
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.exam.models import (
    AnswerRecord,
    Exam,
    ExamParticipant,
    Paper,
    PaperQuestion,
)
from app.modules.identity.models import SysUser
from app.modules.platform.models import AuditLog
from app.modules.question.models import Question, QuestionKnowledge, QuestionOption
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

TENANT = 990301
OTHER_TENANT = 990302


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(AnswerRecord).where(AnswerRecord.tenant_id == tenant_id))
        await session.execute(delete(ExamParticipant).where(ExamParticipant.tenant_id == tenant_id))
        await session.execute(delete(Exam).where(Exam.tenant_id == tenant_id))
        await session.execute(delete(PaperQuestion).where(PaperQuestion.tenant_id == tenant_id))
        await session.execute(delete(Paper).where(Paper.tenant_id == tenant_id))
        question_ids = select(Question.id).where(Question.tenant_id == tenant_id)
        await session.execute(
            delete(QuestionOption).where(QuestionOption.question_id.in_(question_ids))
        )
        await session.execute(
            delete(QuestionKnowledge).where(QuestionKnowledge.question_id.in_(question_ids))
        )
        await session.execute(delete(Question).where(Question.tenant_id == tenant_id))
        await session.execute(delete(SysUser).where(SysUser.tenant_id == tenant_id))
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


def _teacher_headers(tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=21, tenant_id=tenant_id, roles=("TEACHER",))
    return {"Authorization": f"Bearer {token}"}


def _student_headers(student_id: int, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=student_id, tenant_id=tenant_id, roles=("STUDENT",))
    return {"Authorization": f"Bearer {token}"}


async def _make_question(
    tenant_id: int = TENANT,
    *,
    difficulty: float = 0.5,
    kp_ids: tuple[int, ...] = (11,),
    lifecycle: str = "PUBLISHED",
) -> int:
    async with SessionFactory() as session:
        question = Question(
            tenant_id=tenant_id,
            stem=f"题目 {uuid.uuid4().hex}",
            answer="B",
            analysis="由移项可得 B",
            grade_code="C2",
            subject_code="MATH",
            type_code="SINGLE",
            difficulty=difficulty,
            source="MANUAL",
            quality_status="PASS",
            lifecycle_status=lifecycle,
            created_by=21,
        )
        session.add(question)
        await session.flush()
        session.add(
            QuestionOption(
                question_id=question.id, opt_key="A", content="4", is_correct=0, sort_no=0
            )
        )
        session.add(
            QuestionOption(
                question_id=question.id, opt_key="B", content="7", is_correct=1, sort_no=1
            )
        )
        for kp_id in kp_ids:
            session.add(QuestionKnowledge(question_id=question.id, kp_id=kp_id))
        await session.commit()
        return question.id


async def _make_student(
    tenant_id: int = TENANT, *, name: str = "学生A", class_code: str = "G7-3"
) -> int:
    async with SessionFactory() as session:
        user = SysUser(
            tenant_id=tenant_id,
            account=f"s-{uuid.uuid4().hex}",
            password_hash="x",  # noqa: S106 - 测试夹具，无真实凭证
            name=name,
            role_code="STUDENT",
            grade_code="C2",
            class_code=class_code,
            status=1,
        )
        session.add(user)
        await session.commit()
        return user.id


def _create_paper(client: TestClient, **overrides) -> dict:
    payload = {
        "name": "期中测验 · 七年级数学",
        "description": "覆盖一元一次方程",
        "grade": "C2",
        "subject": "MATH",
    }
    payload.update(overrides)
    return client.post("/api/v1/papers", json=payload, headers=_teacher_headers())


def _put_questions(client: TestClient, paper_id: int, items: list[dict]):
    return client.put(
        f"/api/v1/papers/{paper_id}/questions",
        json={"items": items},
        headers=_teacher_headers(),
    )


def _publish(client: TestClient, paper_id: int):
    return client.post(f"/api/v1/papers/{paper_id}/publish", headers=_teacher_headers())


def _prepare_paper(client: TestClient, question_ids: list[int], score: float = 50) -> int:
    paper = _create_paper(client).json()["data"]
    items = [
        {"question_id": question_id, "score": score, "sort_no": index}
        for index, question_id in enumerate(question_ids, start=1)
    ]
    assert _put_questions(client, paper["id"], items).status_code == 200
    assert _publish(client, paper["id"]).status_code == 200
    return paper["id"]


def _window(start_delta_minutes: int = -5, end_delta_minutes: int = 55) -> dict:
    now = datetime.now(UTC)
    return {
        "start_at": (now + timedelta(minutes=start_delta_minutes)).isoformat(),
        "end_at": (now + timedelta(minutes=end_delta_minutes)).isoformat(),
    }


def _create_exam(client: TestClient, paper_id: int, **overrides) -> dict:
    payload = {"paper_id": paper_id, "name": "期中测验", **_window()}
    payload.update(overrides)
    return client.post("/api/v1/exams", json=payload, headers=_teacher_headers())


async def _shift_window(
    exam_id: int, start_delta_minutes: int = -5, end_delta_minutes: int = 55
) -> None:
    """测试辅助：开考前设名单，再直接把考试时间窗挪到当前。"""
    now = datetime.now(UTC).replace(tzinfo=None)
    async with SessionFactory() as session:
        await session.execute(
            update(Exam)
            .where(Exam.id == exam_id)
            .values(
                start_at=now + timedelta(minutes=start_delta_minutes),
                end_at=now + timedelta(minutes=end_delta_minutes),
            )
        )
        await session.commit()


async def test_paper_create_and_detail(clean_db):
    client = TestClient(app)
    resp = _create_paper(client)

    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert data["status"] == "DRAFT"
    assert data["total_score"] == 0
    assert data["questions"] == []
    assert data["description"] == "覆盖一元一次方程"

    detail = client.get(f"/api/v1/papers/{data['id']}", headers=_teacher_headers())
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == data["id"]


async def test_replace_questions_recomputes_totals(clean_db):
    client = TestClient(app)
    paper = _create_paper(client).json()["data"]
    q1 = await _make_question()
    q2 = await _make_question(difficulty=0.7)

    resp = _put_questions(
        client,
        paper["id"],
        [
            {"question_id": q1, "score": 40, "sort_no": 1},
            {"question_id": q2, "score": 60, "sort_no": 2},
        ],
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["total_score"] == 100
    assert [item["question_id"] for item in data["questions"]] == [q1, q2]
    assert [item["sort_no"] for item in data["questions"]] == [1, 2]


async def test_replace_questions_rejects_invalid_items(clean_db):
    client = TestClient(app)
    paper = _create_paper(client).json()["data"]
    q1 = await _make_question()
    draft_q = await _make_question(lifecycle="DRAFT")

    duplicate = _put_questions(
        client,
        paper["id"],
        [
            {"question_id": q1, "score": 10, "sort_no": 1},
            {"question_id": q1, "score": 10, "sort_no": 2},
        ],
    )
    assert duplicate.status_code == 409

    unpublished = _put_questions(
        client, paper["id"], [{"question_id": draft_q, "score": 10, "sort_no": 1}]
    )
    assert unpublished.status_code == 409

    missing = _put_questions(
        client, paper["id"], [{"question_id": 99999999, "score": 10, "sort_no": 1}]
    )
    assert missing.status_code == 404

    gap = _put_questions(client, paper["id"], [{"question_id": q1, "score": 10, "sort_no": 2}])
    assert gap.status_code == 400


async def test_validate_reports_issues_without_blocking(clean_db):
    client = TestClient(app)
    paper = _create_paper(client).json()["data"]

    empty = client.post(f"/api/v1/papers/{paper['id']}/validate", headers=_teacher_headers())
    assert empty.status_code == 200
    assert empty.json()["data"]["passed"] is False
    assert empty.json()["data"]["issues"][0]["code"] == "SCORE"

    q1 = await _make_question()
    q2 = await _make_question()
    _put_questions(
        client,
        paper["id"],
        [
            {"question_id": q1, "score": 50, "sort_no": 1},
            {"question_id": q2, "score": 50, "sort_no": 2},
        ],
    )
    result = client.post(
        f"/api/v1/papers/{paper['id']}/validate", headers=_teacher_headers()
    ).json()["data"]

    codes = {issue["code"] for issue in result["issues"]}
    assert "COVERAGE" in codes
    assert all(issue["level"] != "ERROR" for issue in result["issues"])

    async with SessionFactory() as session:
        session.add(
            PaperQuestion(
                tenant_id=TENANT,
                paper_id=paper["id"],
                question_id=q1,
                score=10,
                sort_no=3,
                snapshot={
                    "stem": "重复题",
                    "type": "SINGLE",
                    "difficulty": 0.5,
                    "kp_ids": [11],
                    "options": [],
                },
                snapshot_hash="0" * 64,
            )
        )
        await session.commit()

    duplicated = client.post(
        f"/api/v1/papers/{paper['id']}/validate", headers=_teacher_headers()
    ).json()["data"]
    assert any(
        issue["code"] == "DUPLICATE" and issue["level"] == "ERROR" for issue in duplicated["issues"]
    )
    assert duplicated["passed"] is False


async def test_publish_requires_questions_and_freezes_paper(clean_db):
    client = TestClient(app)
    paper = _create_paper(client).json()["data"]

    assert _publish(client, paper["id"]).status_code == 409

    q1 = await _make_question()
    _put_questions(client, paper["id"], [{"question_id": q1, "score": 100, "sort_no": 1}])
    published = _publish(client, paper["id"])
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "PUBLISHED"

    assert _publish(client, paper["id"]).status_code == 409
    assert _create_paper(client).status_code == 201
    update = client.put(
        f"/api/v1/papers/{paper['id']}",
        json={"name": "改名", "grade": "C2", "subject": "MATH"},
        headers=_teacher_headers(),
    )
    assert update.status_code == 409
    assert (
        _put_questions(
            client, paper["id"], [{"question_id": q1, "score": 100, "sort_no": 1}]
        ).status_code
        == 409
    )


async def test_create_exam_requires_published_paper_and_valid_window(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    draft_paper = _create_paper(client).json()["data"]
    _put_questions(client, draft_paper["id"], [{"question_id": q1, "score": 100, "sort_no": 1}])

    unpublished = _create_exam(client, draft_paper["id"])
    assert unpublished.status_code == 409
    assert unpublished.json()["code"] == 40901

    assert _publish(client, draft_paper["id"]).status_code == 200

    reversed_window = _create_exam(
        client,
        draft_paper["id"],
        start_at=datetime.now(UTC).isoformat(),
        end_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
    )
    assert reversed_window.status_code == 400

    created = _create_exam(client, draft_paper["id"])
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["status"] == "CREATED"
    assert data["paper_id"] == draft_paper["id"]


async def test_participants_replace_and_validate(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    paper_id = _prepare_paper(client, [q1], score=100)
    exam = _create_exam(client, paper_id, **_window(10, 70)).json()["data"]
    student_a = await _make_student(name="学生A", class_code="G7-3")
    student_b = await _make_student(name="学生B", class_code="G7-3")

    resp = client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student_a, student_b, student_a]},
        headers=_teacher_headers(),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["total"] == 2
    assert {item["student_id"] for item in data["items"]} == {student_a, student_b}
    assert {item["name"] for item in data["items"]} == {"学生A", "学生B"}

    listed = client.get(f"/api/v1/exams/{exam['id']}/participants", headers=_teacher_headers())
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 2

    async with SessionFactory() as session:
        logs = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.tenant_id == TENANT,
                        AuditLog.action == "EXAM_PARTICIPANTS_REPLACE",
                        AuditLog.target_id == exam["id"],
                    )
                )
            )
            .scalars()
            .all()
        )
    assert logs, "名单变更应写入审计日志"
    assert set(logs[-1].after_json["student_ids"]) == {student_a, student_b}

    outsider = await _make_student(tenant_id=OTHER_TENANT)
    invalid = client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student_a, outsider]},
        headers=_teacher_headers(),
    )
    assert invalid.status_code == 400


async def test_participants_locked_after_exam_start(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    paper_id = _prepare_paper(client, [q1], score=100)
    exam = _create_exam(
        client,
        paper_id,
        start_at=(datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
        end_at=(datetime.now(UTC) + timedelta(minutes=50)).isoformat(),
    ).json()["data"]
    student = await _make_student()

    resp = client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student]},
        headers=_teacher_headers(),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


async def test_student_paper_hides_answers_and_checks_window(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    q2 = await _make_question()
    paper_id = _prepare_paper(client, [q1, q2], score=50)
    student = await _make_student()
    exam = _create_exam(client, paper_id, **_window(10, 70)).json()["data"]
    client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student]},
        headers=_teacher_headers(),
    )
    await _shift_window(exam["id"])

    outsider = await _make_student(name="学生B")
    forbidden = client.get(f"/api/v1/exams/{exam['id']}/paper", headers=_student_headers(outsider))
    assert forbidden.status_code == 403

    resp = client.get(f"/api/v1/exams/{exam['id']}/paper", headers=_student_headers(student))
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["exam_id"] == exam["id"]
    assert data["total_score"] == 100
    assert data["duration_minutes"] == 60
    assert len(data["questions"]) == 2
    for question in data["questions"]:
        assert "answer" not in question
        assert "analysis" not in question
        assert question["options"] == [
            {"key": "A", "content": "4"},
            {"key": "B", "content": "7"},
        ]

    detail = client.get(f"/api/v1/exams/{exam['id']}", headers=_teacher_headers())
    assert detail.json()["data"]["status"] == "ONGOING"


async def test_student_paper_rejected_before_start(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    paper_id = _prepare_paper(client, [q1], score=100)
    student = await _make_student()
    exam = _create_exam(
        client,
        paper_id,
        start_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        end_at=(datetime.now(UTC) + timedelta(hours=2)).isoformat(),
    ).json()["data"]
    client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student]},
        headers=_teacher_headers(),
    )

    resp = client.get(f"/api/v1/exams/{exam['id']}/paper", headers=_student_headers(student))
    assert resp.status_code == 403


async def test_submit_is_idempotent_and_rejects_second_submission(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    q2 = await _make_question()
    paper_id = _prepare_paper(client, [q1, q2], score=50)
    student = await _make_student()
    exam = _create_exam(client, paper_id, **_window(10, 70)).json()["data"]
    client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student]},
        headers=_teacher_headers(),
    )
    await _shift_window(exam["id"])

    key = uuid.uuid4().hex
    payload = {
        "answers": [
            {"question_id": q1, "answer": "B", "duration_ms": 42000, "change_cnt": 1},
            {"question_id": q2, "answer": "", "duration_ms": 15000},
        ]
    }
    headers = {**_student_headers(student), "Idempotency-Key": key}

    first = client.post(f"/api/v1/exams/{exam['id']}/submit", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    result = first.json()["data"]
    assert result["submitted"] is True
    assert result["count"] == 2

    replay = client.post(f"/api/v1/exams/{exam['id']}/submit", json=payload, headers=headers)
    assert replay.status_code == 200
    assert replay.json()["data"] == result

    second = client.post(
        f"/api/v1/exams/{exam['id']}/submit",
        json=payload,
        headers={**_student_headers(student), "Idempotency-Key": uuid.uuid4().hex},
    )
    assert second.status_code == 409
    assert second.json()["code"] == 40901


async def test_submit_rejects_foreign_question(clean_db):
    client = TestClient(app)
    q1 = await _make_question()
    foreign = await _make_question()
    paper_id = _prepare_paper(client, [q1], score=100)
    student = await _make_student()
    exam = _create_exam(client, paper_id, **_window(10, 70)).json()["data"]
    client.put(
        f"/api/v1/exams/{exam['id']}/participants",
        json={"student_ids": [student]},
        headers=_teacher_headers(),
    )
    await _shift_window(exam["id"])

    resp = client.post(
        f"/api/v1/exams/{exam['id']}/submit",
        json={"answers": [{"question_id": foreign, "answer": "B"}]},
        headers=_student_headers(student),
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 40001
