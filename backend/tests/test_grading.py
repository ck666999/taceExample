"""M4 阅卷成绩集成测试：判分、复核、改分、报告、成绩与导出。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_grading.py -q
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO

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
from app.modules.grading.models import GradingReviewLog, GradingTask
from app.modules.identity.models import SysUser
from app.modules.platform.models import AiTask
from app.modules.question.models import Question, QuestionKnowledge, QuestionOption
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import delete, func, select, update

TENANT = 990401
OTHER_TENANT = 990402


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(
            delete(GradingReviewLog).where(GradingReviewLog.tenant_id == tenant_id)
        )
        await session.execute(delete(GradingTask).where(GradingTask.tenant_id == tenant_id))
        await session.execute(delete(AiTask).where(AiTask.tenant_id == tenant_id))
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
    *,
    question_type: str,
    answer: str,
    options: tuple[str, ...] = (),
    ratio: float = 0.5,
) -> int:
    async with SessionFactory() as session:
        question = Question(
            tenant_id=TENANT,
            stem=f"题目 {uuid.uuid4().hex}",
            answer=answer,
            analysis="解析略",
            grade_code="C2",
            subject_code="MATH",
            type_code=question_type,
            difficulty=ratio,
            source="MANUAL",
            quality_status="PASS",
            lifecycle_status="PUBLISHED",
            created_by=21,
        )
        session.add(question)
        await session.flush()
        for index, key in enumerate(options):
            session.add(
                QuestionOption(
                    question_id=question.id,
                    opt_key=key,
                    content=f"选项 {key}",
                    is_correct=1 if key in answer else 0,
                    sort_no=index,
                )
            )
        session.add(QuestionKnowledge(question_id=question.id, kp_id=11))
        await session.commit()
        return question.id


async def _make_student(name: str, tenant_id: int = TENANT) -> int:
    async with SessionFactory() as session:
        user = SysUser(
            tenant_id=tenant_id,
            account=f"s-{uuid.uuid4().hex}",
            password_hash="x",  # noqa: S106 - 测试夹具，无真实凭证
            name=name,
            role_code="STUDENT",
            grade_code="C2",
            class_code="G7-3",
            status=1,
        )
        session.add(user)
        await session.commit()
        return user.id


def _window(start_minutes: int = 10, end_minutes: int = 70) -> dict:
    now = datetime.now(UTC)
    return {
        "start_at": (now + timedelta(minutes=start_minutes)).isoformat(),
        "end_at": (now + timedelta(minutes=end_minutes)).isoformat(),
    }


async def _shift_window(exam_id: int) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    async with SessionFactory() as session:
        await session.execute(
            update(Exam)
            .where(Exam.id == exam_id)
            .values(
                start_at=now - timedelta(minutes=5),
                end_at=now + timedelta(minutes=55),
            )
        )
        await session.commit()


async def _build_exam(
    client: TestClient,
    questions: list[tuple[int, float]],
    student_ids: list[int],
) -> int:
    paper = client.post(
        "/api/v1/papers",
        json={"name": "阅卷测试卷", "grade": "C2", "subject": "MATH"},
        headers=_teacher_headers(),
    ).json()["data"]
    items = [
        {"question_id": question_id, "score": score, "sort_no": index}
        for index, (question_id, score) in enumerate(questions, start=1)
    ]
    assert (
        client.put(
            f"/api/v1/papers/{paper['id']}/questions",
            json={"items": items},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/papers/{paper['id']}/publish", headers=_teacher_headers()).status_code
        == 200
    )
    exam = client.post(
        "/api/v1/exams",
        json={"paper_id": paper["id"], "name": "阅卷测试考试", **_window()},
        headers=_teacher_headers(),
    ).json()["data"]
    assert (
        client.put(
            f"/api/v1/exams/{exam['id']}/participants",
            json={"student_ids": student_ids},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )
    await _shift_window(exam["id"])
    return exam["id"]


def _submit(client: TestClient, exam_id: int, student_id: int, answers: list[dict]) -> None:
    resp = client.post(
        f"/api/v1/exams/{exam_id}/submit",
        json={"answers": answers},
        headers={
            **_student_headers(student_id),
            "Idempotency-Key": uuid.uuid4().hex,
        },
    )
    assert resp.status_code == 200, resp.text


def _grade(client: TestClient, exam_id: int):
    return client.post(f"/api/v1/exams/{exam_id}/grade", headers=_teacher_headers())


async def _answers(exam_id: int) -> list[AnswerRecord]:
    async with SessionFactory() as session:
        stmt = (
            select(AnswerRecord)
            .where(
                AnswerRecord.tenant_id == TENANT,
                AnswerRecord.exam_id == exam_id,
            )
            .order_by(AnswerRecord.id)
        )
        return list((await session.execute(stmt)).scalars().all())


async def test_objective_rule_grading_and_progress(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    multi = await _make_question(question_type="MULTI", answer="AB", options=("A", "B", "C"))
    judge = await _make_question(question_type="JUDGE", answer="T")
    fill = await _make_question(question_type="FILL", answer="x=7|7")
    student = await _make_student("学生A")
    exam_id = await _build_exam(
        client,
        [(single, 10), (multi, 10), (judge, 10), (fill, 10)],
        [student],
    )
    _submit(
        client,
        exam_id,
        student,
        [
            {"question_id": single, "answer": "b"},
            {"question_id": multi, "answer": "BA"},
            {"question_id": judge, "answer": "对"},
            {"question_id": fill, "answer": " x = 7 "},
        ],
    )

    resp = _grade(client, exam_id)
    assert resp.status_code == 202, resp.text
    task = resp.json()["data"]
    assert task["status"] == "SUCCESS"
    assert (task["total"], task["done"], task["failed"]) == (4, 4, 0)

    progress = client.get(
        f"/api/v1/exams/{exam_id}/grade/tasks", headers=_teacher_headers()
    ).json()["data"]
    assert progress["status"] == "SUCCESS"
    assert (progress["total"], progress["done"]) == (4, 4)

    scores = client.get(f"/api/v1/exams/{exam_id}/scores", headers=_teacher_headers()).json()[
        "data"
    ]
    row = scores["list"][0]
    assert row["total_score"] == 40
    assert row["objective_score"] == 40
    assert row["subjective_score"] == 0
    assert row["status"] == "DONE"

    records = await _answers(exam_id)
    assert all(record.grader_type == "RULE" for record in records)
    assert all(record.is_correct == 1 for record in records)

    async with SessionFactory() as session:
        exam = await session.get(Exam, exam_id)
        assert exam.status == "FINISHED"

    published = client.post(f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers())
    assert published.status_code == 200, published.text
    assert published.json()["data"]["status"] == "GRADED"
    assert published.json()["data"]["published"] is True

    async with SessionFactory() as session:
        exam = await session.get(Exam, exam_id)
        assert exam.status == "GRADED"


async def test_wrong_objective_answers_get_zero(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    multi = await _make_question(question_type="MULTI", answer="AB", options=("A", "B", "C"))
    student = await _make_student("学生B")
    exam_id = await _build_exam(client, [(single, 10), (multi, 10)], [student])
    _submit(
        client,
        exam_id,
        student,
        [
            {"question_id": single, "answer": "A"},
            {"question_id": multi, "answer": "AC"},
        ],
    )

    assert _grade(client, exam_id).status_code == 202
    records = await _answers(exam_id)
    assert [float(record.score) for record in records] == [0, 0]
    assert all(record.is_correct == 0 for record in records)
    score_row = client.get(f"/api/v1/exams/{exam_id}/scores", headers=_teacher_headers()).json()[
        "data"
    ]["list"][0]
    assert score_row["total_score"] == 0


async def test_subjective_low_confidence_enters_review_queue(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="设未知数列方程")
    calc = await _make_question(question_type="CALC", answer="x=7")
    student = await _make_student("学生C")
    exam_id = await _build_exam(client, [(short, 10), (calc, 10)], [student])
    _submit(
        client,
        exam_id,
        student,
        [
            {"question_id": short, "answer": "设 x 为未知数"},
            {"question_id": calc, "answer": "x=7"},
        ],
    )

    assert _grade(client, exam_id).status_code == 202
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue", headers=_teacher_headers()).json()[
        "data"
    ]
    assert queue["total"] == 2
    assert [item["question_id"] for item in queue["items"]] == [short, calc]
    for item in queue["items"]:
        assert item["needs_human"] is True
        assert item["confidence"] < 0.60
        assert item["score"] == 0
        assert item["rubric"]
        assert item["rubric"][0]["max"] == 10

    records = await _answers(exam_id)
    assert all(record.grading_status == "NEEDS_REVIEW" for record in records)
    assert all(record.grader_type == "AI" for record in records)

    scores = client.get(f"/api/v1/exams/{exam_id}/scores", headers=_teacher_headers()).json()[
        "data"
    ]
    assert scores["list"][0]["status"] == "REVIEWING"


async def test_manual_score_updates_queue_scores_and_writes_log(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="设未知数列方程求解")
    student = await _make_student("学生D")
    exam_id = await _build_exam(client, [(short, 10)], [student])
    _submit(client, exam_id, student, [{"question_id": short, "answer": "设 x"}])
    assert _grade(client, exam_id).status_code == 202

    answer = (await _answers(exam_id))[0]
    resp = client.put(
        f"/api/v1/exams/{exam_id}/answers/{answer.id}/score",
        json={"score": 8, "reason": "辅助线正确，补加步骤分"},
        headers=_teacher_headers(),
    )
    assert resp.status_code == 200, resp.text
    item = resp.json()["data"]
    assert item["score"] == 8
    assert item["needs_human"] is False

    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue", headers=_teacher_headers()).json()[
        "data"
    ]
    assert queue["total"] == 0

    scores = client.get(f"/api/v1/exams/{exam_id}/scores", headers=_teacher_headers()).json()[
        "data"
    ]["list"][0]
    assert scores["total_score"] == 8
    assert scores["subjective_score"] == 8
    assert scores["status"] == "DONE"

    async with SessionFactory() as session:
        logs = list(
            (
                await session.execute(
                    select(GradingReviewLog).where(
                        GradingReviewLog.tenant_id == TENANT,
                        GradingReviewLog.answer_id == answer.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(logs) == 1
        assert float(logs[0].before_score) == 0
        assert float(logs[0].after_score) == 8
        assert logs[0].reason == "辅助线正确，补加步骤分"
        assert logs[0].operator_id == 21
        participant = (
            await session.execute(
                select(ExamParticipant).where(
                    ExamParticipant.tenant_id == TENANT,
                    ExamParticipant.exam_id == exam_id,
                    ExamParticipant.student_id == answer.student_id,
                )
            )
        ).scalar_one()
        assert float(participant.total_score) == 8


async def test_manual_score_validation(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="要点")
    student = await _make_student("学生E")
    exam_id = await _build_exam(client, [(short, 10)], [student])
    _submit(client, exam_id, student, [{"question_id": short, "answer": "答案"}])
    assert _grade(client, exam_id).status_code == 202
    answer = (await _answers(exam_id))[0]

    over = client.put(
        f"/api/v1/exams/{exam_id}/answers/{answer.id}/score",
        json={"score": 11, "reason": "超分"},
        headers=_teacher_headers(),
    )
    assert over.status_code == 400
    assert over.json()["code"] == 40001

    empty_reason = client.put(
        f"/api/v1/exams/{exam_id}/answers/{answer.id}/score",
        json={"score": 5, "reason": "  "},
        headers=_teacher_headers(),
    )
    assert empty_reason.status_code == 400
    assert empty_reason.json()["code"] == 40001

    missing = client.put(
        f"/api/v1/exams/{exam_id}/answers/99999999/score",
        json={"score": 5, "reason": "不存在"},
        headers=_teacher_headers(),
    )
    assert missing.status_code == 404

    foreign = client.put(
        f"/api/v1/exams/{exam_id}/answers/{answer.id}/score",
        json={"score": 5, "reason": "跨租户"},
        headers=_teacher_headers(OTHER_TENANT),
    )
    assert foreign.status_code == 404


async def test_grade_requires_answers(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="要点")
    student = await _make_student("学生F")
    exam_id = await _build_exam(client, [(short, 10)], [student])

    resp = _grade(client, exam_id)
    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


async def test_report_requires_graded_exam_and_computes_stats(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    short = await _make_question(question_type="SHORT", answer="要点")
    good = await _make_student("学生G")
    weak = await _make_student("学生H")
    exam_id = await _build_exam(client, [(single, 20), (short, 20)], [good, weak])

    before = client.get(f"/api/v1/exams/{exam_id}/report", headers=_teacher_headers())
    assert before.status_code == 409

    _submit(
        client,
        exam_id,
        good,
        [{"question_id": single, "answer": "B"}, {"question_id": short, "answer": "好"}],
    )
    _submit(
        client,
        exam_id,
        weak,
        [{"question_id": single, "answer": "A"}, {"question_id": short, "answer": "差"}],
    )
    assert _grade(client, exam_id).status_code == 202

    # 主观题低置信全部待复核，先人工给分以形成完整统计
    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue", headers=_teacher_headers()).json()[
        "data"
    ]
    assert queue["total"] == 2
    for item in queue["items"]:
        grant = 20 if item["student_id"] == good else 0
        resp = client.put(
            f"/api/v1/exams/{exam_id}/answers/{item['answer_id']}/score",
            json={"score": grant, "reason": "复核"},
            headers=_teacher_headers(),
        )
        assert resp.status_code == 200

    report = client.get(f"/api/v1/exams/{exam_id}/report", headers=_teacher_headers()).json()[
        "data"
    ]
    assert report["exam_id"] == exam_id
    stats = report["stats"]
    assert stats["avg"] == 20
    assert stats["max"] == 40
    assert stats["min"] == 0
    assert stats["pass_rate"] == 0.5
    assert len(report["questions"]) == 2
    assert report["questions"][0]["question_id"] == single
    assert report["questions"][0]["correct_rate"] == 0.5
    assert report["questions"][0]["avg_score"] == 10
    assert report["suggestions"]

    distribution = report["score_distribution"]
    assert len(distribution) == 5
    assert sum(bucket["count"] for bucket in distribution) == 2
    assert distribution[0]["count"] == 1
    assert distribution[-1]["count"] == 1
    assert distribution[-1]["ratio"] == 0.5

    knowledge_points = report["knowledge_points"]
    assert len(knowledge_points) == 1
    point = knowledge_points[0]
    assert point["kp_id"] == 11
    assert point["name"] == "知识点 #11"
    assert point["full_score"] == 40
    assert point["avg_score"] == 10
    assert point["correct_rate"] == 0.5


async def test_scores_list_and_export_xlsx(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    student = await _make_student("学生I")
    exam_id = await _build_exam(client, [(single, 10)], [student])
    _submit(client, exam_id, student, [{"question_id": single, "answer": "B"}])
    assert _grade(client, exam_id).status_code == 202

    scores = client.get(
        f"/api/v1/exams/{exam_id}/scores?page=1&page_size=20",
        headers=_teacher_headers(),
    ).json()["data"]
    assert scores["page"] == 1
    assert scores["total"] == 1
    assert scores["list"][0]["name"] == "学生I"

    resp = client.get(f"/api/v1/exams/{exam_id}/export?format=xlsx", headers=_teacher_headers())
    assert resp.status_code == 200
    assert "spreadsheetml" in resp.headers["content-type"]
    workbook = load_workbook(BytesIO(resp.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    assert rows[0] == (
        "student_id",
        "name",
        "total_score",
        "objective_score",
        "subjective_score",
        "status",
    )
    assert rows[1][0] == student
    assert rows[1][2] == 10

    invalid = client.get(f"/api/v1/exams/{exam_id}/export?format=csv", headers=_teacher_headers())
    assert invalid.status_code == 400


async def test_regrade_is_idempotent_and_keeps_manual_score(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="要点")
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    student = await _make_student("学生J")
    exam_id = await _build_exam(client, [(short, 10), (single, 10)], [student])
    _submit(
        client,
        exam_id,
        student,
        [{"question_id": short, "answer": "答案"}, {"question_id": single, "answer": "B"}],
    )
    assert _grade(client, exam_id).status_code == 202

    answer = next(record for record in await _answers(exam_id) if record.question_id == short)
    updated = client.put(
        f"/api/v1/exams/{exam_id}/answers/{answer.id}/score",
        json={"score": 6, "reason": "人工复核给分"},
        headers=_teacher_headers(),
    )
    assert updated.status_code == 200

    again = _grade(client, exam_id)
    assert again.status_code == 202, again.text
    assert again.json()["data"]["status"] == "SUCCESS"

    async with SessionFactory() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(GradingTask)
                .where(GradingTask.tenant_id == TENANT, GradingTask.exam_id == exam_id)
            )
        ).scalar_one()
    assert count == 2

    row = client.get(f"/api/v1/exams/{exam_id}/scores", headers=_teacher_headers()).json()["data"][
        "list"
    ][0]
    assert row["total_score"] == 16
    assert row["subjective_score"] == 6


async def test_review_queue_exposes_question_detail_and_filters(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="要点甲")
    calc = await _make_question(question_type="CALC", answer="x=7")
    first = await _make_student("学生K")
    second = await _make_student("学生L")
    exam_id = await _build_exam(client, [(short, 10), (calc, 10)], [first, second])
    _submit(
        client,
        exam_id,
        first,
        [
            {"question_id": short, "answer": "甲的作答"},
            {"question_id": calc, "answer": "x=7"},
        ],
    )
    _submit(
        client,
        exam_id,
        second,
        [
            {"question_id": short, "answer": "乙的作答"},
            {"question_id": calc, "answer": "x=9"},
        ],
    )
    assert _grade(client, exam_id).status_code == 202

    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue", headers=_teacher_headers()).json()[
        "data"
    ]
    assert queue["total"] == 4
    for item in queue["items"]:
        assert item["stem"]
        assert item["type"] in {"SHORT", "CALC"}
        assert item["answer"]
        assert item["needs_human"] is True

    by_question = client.get(
        f"/api/v1/exams/{exam_id}/review-queue",
        params={"question_id": short},
        headers=_teacher_headers(),
    ).json()["data"]
    assert by_question["total"] == 2
    assert {item["question_id"] for item in by_question["items"]} == {short}
    assert {item["answer"] for item in by_question["items"]} == {"甲的作答", "乙的作答"}

    by_student = client.get(
        f"/api/v1/exams/{exam_id}/review-queue",
        params={"student_id": first},
        headers=_teacher_headers(),
    ).json()["data"]
    assert by_student["total"] == 2
    assert {item["student_id"] for item in by_student["items"]} == {first}

    target = (await _answers(exam_id))[0]
    async with SessionFactory() as session:
        await session.execute(
            update(AnswerRecord)
            .where(AnswerRecord.id == target.id)
            .values(confidence=Decimal("0.900"))
        )
        await session.commit()
    filtered = client.get(
        f"/api/v1/exams/{exam_id}/review-queue",
        params={"max_confidence": 0.5},
        headers=_teacher_headers(),
    ).json()["data"]
    assert filtered["total"] == 3


async def test_publish_withdraw_and_student_score_detail(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    student = await _make_student("学生M")
    exam_id = await _build_exam(client, [(single, 10)], [student])
    _submit(client, exam_id, student, [{"question_id": single, "answer": "B"}])
    assert _grade(client, exam_id).status_code == 202

    early = client.get(f"/api/v1/exams/{exam_id}/my-score", headers=_student_headers(student))
    assert early.status_code == 409
    my_exams = client.get("/api/v1/exams/my", headers=_student_headers(student)).json()["data"][
        "list"
    ]
    assert my_exams[0]["total_score"] is None

    published = client.post(f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers())
    assert published.status_code == 200, published.text

    detail = client.get(
        f"/api/v1/exams/{exam_id}/my-score", headers=_student_headers(student)
    ).json()["data"]
    assert detail["exam_id"] == exam_id
    assert detail["total_score"] == 10
    assert detail["full_score"] == 10
    assert len(detail["questions"]) == 1
    question = detail["questions"][0]
    assert question["question_id"] == single
    assert question["score"] == 10
    assert question["answer"] == "B"
    assert question["correct_answer"] == "B"
    assert question["analysis"] == "解析略"
    assert question["type"] == "SINGLE"
    assert question["stem"]

    visible = client.get("/api/v1/exams/my", headers=_student_headers(student)).json()["data"][
        "list"
    ]
    assert visible[0]["total_score"] == 10

    withdrawn = client.post(f"/api/v1/exams/{exam_id}/withdraw-scores", headers=_teacher_headers())
    assert withdrawn.status_code == 200
    assert withdrawn.json()["data"]["published"] is False
    assert (
        client.get(
            f"/api/v1/exams/{exam_id}/my-score", headers=_student_headers(student)
        ).status_code
        == 409
    )
    hidden = client.get("/api/v1/exams/my", headers=_student_headers(student)).json()["data"][
        "list"
    ]
    assert hidden[0]["total_score"] is None

    republished = client.post(f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers())
    assert republished.status_code == 200

    outsider = await _make_student("学生N")
    forbidden = client.get(f"/api/v1/exams/{exam_id}/my-score", headers=_student_headers(outsider))
    assert forbidden.status_code == 403


async def test_publish_requires_finished_and_fully_graded(clean_db):
    client = TestClient(app)
    short = await _make_question(question_type="SHORT", answer="要点")
    student = await _make_student("学生O")
    exam_id = await _build_exam(client, [(short, 10)], [student])

    not_finished = client.post(
        f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers()
    )
    assert not_finished.status_code == 409
    assert not_finished.json()["code"] == 40901

    _submit(client, exam_id, student, [{"question_id": short, "answer": "作答"}])
    assert _grade(client, exam_id).status_code == 202

    pending = client.post(f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers())
    assert pending.status_code == 409
    assert pending.json()["code"] == 40901

    queue = client.get(f"/api/v1/exams/{exam_id}/review-queue", headers=_teacher_headers()).json()[
        "data"
    ]
    assert (
        client.put(
            f"/api/v1/exams/{exam_id}/answers/{queue['items'][0]['answer_id']}/score",
            json={"score": 8, "reason": "复核"},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )

    published = client.post(f"/api/v1/exams/{exam_id}/publish-scores", headers=_teacher_headers())
    assert published.status_code == 200, published.text


async def test_scores_list_supports_status_and_keyword_filters(clean_db):
    client = TestClient(app)
    single = await _make_question(question_type="SINGLE", answer="B", options=("A", "B"))
    first = await _make_student("筛选甲")
    second = await _make_student("筛选乙")
    exam_id = await _build_exam(client, [(single, 10)], [first, second])
    _submit(client, exam_id, first, [{"question_id": single, "answer": "B"}])
    _submit(client, exam_id, second, [{"question_id": single, "answer": "A"}])
    assert _grade(client, exam_id).status_code == 202

    done = client.get(
        f"/api/v1/exams/{exam_id}/scores",
        params={"status": "DONE"},
        headers=_teacher_headers(),
    ).json()["data"]
    assert done["total"] == 2

    keyword = client.get(
        f"/api/v1/exams/{exam_id}/scores",
        params={"keyword": "筛选甲"},
        headers=_teacher_headers(),
    ).json()["data"]
    assert keyword["total"] == 1
    assert keyword["list"][0]["student_id"] == first

    reviewing = client.get(
        f"/api/v1/exams/{exam_id}/scores",
        params={"status": "REVIEWING"},
        headers=_teacher_headers(),
    ).json()["data"]
    assert reviewing["total"] == 0
