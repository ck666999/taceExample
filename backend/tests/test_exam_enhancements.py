"""M6 考试域补齐测试：试卷列表、Word 导出、学生「我的考试」。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_exam_enhancements.py -q
"""

import uuid
from datetime import UTC, datetime, timedelta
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
from app.modules.identity.models import SysUser
from app.modules.question.models import Question, QuestionKnowledge, QuestionOption
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

TENANT = 990701
OTHER_TENANT = 990702
STUDENT = 701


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


def _student_headers(student_id: int = STUDENT, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=student_id, tenant_id=tenant_id, roles=("STUDENT",))
    return {"Authorization": f"Bearer {token}"}


async def _make_published_question(
    tenant_id: int = TENANT,
    stem: str = "导出测试题",
    *,
    type_code: str = "SINGLE",
    difficulty: float = 0.5,
    lifecycle: str = "PUBLISHED",
) -> int:
    async with SessionFactory() as session:
        question = Question(
            tenant_id=tenant_id,
            stem=stem,
            answer="B",
            grade_code="C2",
            subject_code="MATH",
            type_code=type_code,
            difficulty=difficulty,
            source="MANUAL",
            quality_status="PASS",
            lifecycle_status=lifecycle,
        )
        session.add(question)
        await session.flush()
        session.add(
            QuestionOption(
                question_id=question.id, opt_key="A", content="选项 A", is_correct=0, sort_no=0
            )
        )
        session.add(
            QuestionOption(
                question_id=question.id, opt_key="B", content="选项 B", is_correct=1, sort_no=1
            )
        )
        session.add(QuestionKnowledge(question_id=question.id, kp_id=11))
        await session.commit()
        return question.id


def _create_paper_with_questions(client: TestClient, question_ids: list[int]) -> int:
    paper = client.post(
        "/api/v1/papers",
        json={"name": "M6 测试卷", "grade": "C2", "subject": "MATH", "description": "说明文字"},
        headers=_teacher_headers(),
    ).json()["data"]
    items = [
        {"question_id": qid, "score": 50, "sort_no": index}
        for index, qid in enumerate(question_ids, start=1)
    ]
    assert (
        client.put(
            f"/api/v1/papers/{paper['id']}/questions",
            json={"items": items},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )
    return paper["id"]


async def test_papers_list_pagination_and_tenant_isolation(clean_db):
    client = TestClient(app)
    first = await _make_published_question(stem="列表题1")
    second = await _make_published_question(stem="列表题2")
    _create_paper_with_questions(client, [first])
    _create_paper_with_questions(client, [second])
    await _make_published_question(tenant_id=OTHER_TENANT, stem="他人题")

    listing = client.get(
        "/api/v1/papers", params={"page": 1, "page_size": 1}, headers=_teacher_headers()
    ).json()["data"]
    assert listing["total"] == 2
    assert len(listing["list"]) == 1

    other = client.get("/api/v1/papers", headers=_teacher_headers(OTHER_TENANT)).json()["data"]
    assert other["total"] == 0


async def test_export_paper_docx_contains_stem_and_options(clean_db):
    client = TestClient(app)
    question_id = await _make_published_question(stem="一元一次方程求解")
    paper_id = _create_paper_with_questions(client, [question_id])

    resp = client.get(
        f"/api/v1/papers/{paper_id}/export",
        params={"format": "docx"},
        headers=_teacher_headers(),
    )
    assert resp.status_code == 200, resp.text
    assert "wordprocessingml" in resp.headers["content-type"]
    document = Document(BytesIO(resp.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "M6 测试卷" in text
    assert "一元一次方程求解" in text
    assert "A. 选项 A" in text
    assert "B. 选项 B" in text
    # 取卷/导出均不应泄露答案
    assert "答案" not in text

    invalid = client.get(
        f"/api/v1/papers/{paper_id}/export",
        params={"format": "pdf"},
        headers=_teacher_headers(),
    )
    assert invalid.status_code == 400

    other_paper = _create_paper_with_questions(client, [question_id])
    foreign = client.get(
        f"/api/v1/papers/{other_paper}/export",
        params={"format": "docx"},
        headers=_teacher_headers(OTHER_TENANT),
    )
    assert foreign.status_code == 404


async def test_my_exams_lists_submission_and_score(clean_db):
    client = TestClient(app)
    question_id = await _make_published_question()
    paper_id = _create_paper_with_questions(client, [question_id])
    assert (
        client.post(f"/api/v1/papers/{paper_id}/publish", headers=_teacher_headers()).status_code
        == 200
    )

    now = datetime.now(UTC)
    exam = client.post(
        "/api/v1/exams",
        json={
            "paper_id": paper_id,
            "name": "M6 我的考试",
            "start_at": (now + timedelta(minutes=10)).isoformat(),
            "end_at": (now + timedelta(minutes=70)).isoformat(),
        },
        headers=_teacher_headers(),
    ).json()["data"]
    async with SessionFactory() as session:
        user = SysUser(
            tenant_id=TENANT,
            account="m6-student",
            password_hash="x",  # noqa: S106 - 测试夹具
            name="学生M6",
            role_code="STUDENT",
            status=1,
        )
        session.add(user)
        await session.flush()
        await session.commit()
        student_id = user.id

    assert (
        client.put(
            f"/api/v1/exams/{exam['id']}/participants",
            json={"student_ids": [student_id]},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )
    # 名单设置完成后，将时间窗口平移到「进行中」
    async with SessionFactory() as session:
        await session.execute(
            update(Exam)
            .where(Exam.id == exam["id"])
            .values(
                start_at=now - timedelta(minutes=5),
                end_at=now + timedelta(minutes=55),
            )
        )
        await session.commit()

    mine = client.get("/api/v1/exams/my", headers=_student_headers(student_id)).json()["data"]
    assert mine["total"] == 1
    row = mine["list"][0]
    assert row["exam_id"] == exam["id"]
    assert row["submitted"] is False
    assert row["total_score"] is None

    # 其他学生不应看到本场考试
    others = client.get("/api/v1/exams/my", headers=_student_headers(999)).json()["data"]
    assert others["total"] == 0

    # 交卷后状态翻转
    submit = client.post(
        f"/api/v1/exams/{exam['id']}/submit",
        json={"answers": [{"question_id": question_id, "answer": "B"}]},
        headers={
            **_student_headers(student_id),
            "Idempotency-Key": f"m6-submit-{uuid.uuid4().hex}",
        },
    )
    assert submit.status_code == 200, submit.text
    mine = client.get("/api/v1/exams/my", headers=_student_headers(student_id)).json()["data"]
    assert mine["list"][0]["submitted"] is True

    # 阅卷完成后未发布成绩，学生端不展示总分
    assert (
        client.post(f"/api/v1/exams/{exam['id']}/grade", headers=_teacher_headers()).status_code
        == 202
    )
    mine = client.get("/api/v1/exams/my", headers=_student_headers(student_id)).json()["data"]
    assert mine["list"][0]["total_score"] is None

    # 教师发布成绩后展示总分
    assert (
        client.post(
            f"/api/v1/exams/{exam['id']}/publish-scores", headers=_teacher_headers()
        ).status_code
        == 200
    )
    mine = client.get("/api/v1/exams/my", headers=_student_headers(student_id)).json()["data"]
    assert mine["list"][0]["total_score"] == 50


# ---- M8：规则组卷、试卷复制/作废、考试生命周期 ----


async def _make_student(account: str, name: str) -> int:
    async with SessionFactory() as session:
        user = SysUser(
            tenant_id=TENANT,
            account=account,
            password_hash="x",  # noqa: S106 - 测试夹具
            name=name,
            role_code="STUDENT",
            status=1,
        )
        session.add(user)
        await session.flush()
        await session.commit()
        return user.id


def _create_paper(client: TestClient, name: str = "M8 规则组卷卷") -> int:
    resp = client.post(
        "/api/v1/papers",
        json={"name": name, "grade": "C2", "subject": "MATH"},
        headers=_teacher_headers(),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["id"]


async def test_assemble_preview_commit_and_insufficient(clean_db):
    client = TestClient(app)
    single_ids = [await _make_published_question(stem=f"组卷单选{index}") for index in range(3)]
    judge_ids = [
        await _make_published_question(stem=f"组卷判断{index}", type_code="JUDGE")
        for index in range(2)
    ]
    draft_id = await _make_published_question(stem="组卷草稿题", lifecycle="DRAFT")
    paper_id = _create_paper(client)

    rules = [
        {"count": 2, "type": "SINGLE", "score": 5},
        {"count": 1, "type": "JUDGE", "score": 10},
    ]
    preview = client.post(
        f"/api/v1/papers/{paper_id}/assemble",
        json={"rules": rules, "preview": True},
        headers=_teacher_headers(),
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()["data"]
    assert preview_data["preview"] is True
    assert preview_data["question_count"] == 3
    assert preview_data["total_score"] == 20
    assert draft_id not in {item["question_id"] for item in preview_data["items"]}

    untouched = client.get(f"/api/v1/papers/{paper_id}", headers=_teacher_headers()).json()["data"]
    assert untouched["questions"] == []

    commit = client.post(
        f"/api/v1/papers/{paper_id}/assemble",
        json={"rules": rules, "preview": False},
        headers=_teacher_headers(),
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["data"]["preview"] is False
    paper = client.get(f"/api/v1/papers/{paper_id}", headers=_teacher_headers()).json()["data"]
    assert len(paper["questions"]) == 3
    assert paper["total_score"] == 20
    assert [row["sort_no"] for row in paper["questions"]] == [1, 2, 3]
    picked = {row["question_id"] for row in paper["questions"]}
    assert picked <= set(single_ids) | set(judge_ids)

    insufficient = client.post(
        f"/api/v1/papers/{paper_id}/assemble",
        json={"rules": [{"count": 99, "type": "SINGLE", "score": 5}]},
        headers=_teacher_headers(),
    )
    assert insufficient.status_code == 400
    assert "可用题目不足" in insufficient.json()["message"]

    appended = client.post(
        f"/api/v1/papers/{paper_id}/assemble",
        json={
            "rules": [{"count": 1, "type": "SINGLE", "score": 5}],
            "mode": "APPEND",
        },
        headers=_teacher_headers(),
    )
    assert appended.status_code == 200, appended.text
    assert appended.json()["data"]["question_count"] == 4

    foreign = client.post(
        f"/api/v1/papers/{paper_id}/assemble",
        json={"rules": rules},
        headers=_teacher_headers(OTHER_TENANT),
    )
    assert foreign.status_code == 404


async def test_paper_duplicate_archive_and_delete(clean_db):
    client = TestClient(app)
    first = await _make_published_question(stem="复制题一")
    second = await _make_published_question(stem="复制题二", type_code="JUDGE")
    paper_id = _create_paper_with_questions(client, [first, second])

    copied = client.post(f"/api/v1/papers/{paper_id}/duplicate", headers=_teacher_headers())
    assert copied.status_code == 201, copied.text
    copy = copied.json()["data"]
    assert copy["id"] != paper_id
    assert copy["name"].endswith("副本")
    assert copy["status"] == "DRAFT"
    assert copy["total_score"] == 100
    assert copy["questions"] == [
        {"question_id": first, "score": 50.0, "sort_no": 1},
        {"question_id": second, "score": 50.0, "sort_no": 2},
    ]

    archived = client.post(f"/api/v1/papers/{copy['id']}/archive", headers=_teacher_headers())
    assert archived.status_code == 200
    assert archived.json()["data"]["status"] == "ARCHIVED"
    again = client.post(f"/api/v1/papers/{copy['id']}/archive", headers=_teacher_headers())
    assert again.status_code == 409
    blocked_copy = client.post(f"/api/v1/papers/{copy['id']}/duplicate", headers=_teacher_headers())
    assert blocked_copy.status_code == 409

    draft_id = _create_paper(client, "M8 待删除卷")
    assert (
        client.delete(f"/api/v1/papers/{draft_id}", headers=_teacher_headers()).status_code == 200
    )
    assert client.get(f"/api/v1/papers/{draft_id}", headers=_teacher_headers()).status_code == 404

    published_paper = _create_paper_with_questions(client, [first])
    assert (
        client.post(
            f"/api/v1/papers/{published_paper}/publish", headers=_teacher_headers()
        ).status_code
        == 200
    )
    blocked_delete = client.delete(f"/api/v1/papers/{published_paper}", headers=_teacher_headers())
    assert blocked_delete.status_code == 409

    async with SessionFactory() as session:
        exam = Exam(
            tenant_id=TENANT,
            paper_id=published_paper,
            name="M8 引用中考试",
            status="ONGOING",
            duration_minutes=60,
        )
        session.add(exam)
        await session.commit()
        exam_id = exam.id
    blocked_archive = client.post(
        f"/api/v1/papers/{published_paper}/archive", headers=_teacher_headers()
    )
    assert blocked_archive.status_code == 409
    async with SessionFactory() as session:
        await session.execute(update(Exam).where(Exam.id == exam_id).values(status="FINISHED"))
        await session.commit()
    allowed_archive = client.post(
        f"/api/v1/papers/{published_paper}/archive", headers=_teacher_headers()
    )
    assert allowed_archive.status_code == 200


async def test_exam_lifecycle_update_start_finish_delete(clean_db):
    client = TestClient(app)
    question_id = await _make_published_question(stem="M8 生命周期考题")
    paper_id = _create_paper_with_questions(client, [question_id])
    assert (
        client.post(f"/api/v1/papers/{paper_id}/publish", headers=_teacher_headers()).status_code
        == 200
    )
    student_id = await _make_student("m8-student", "学生M8")
    now = datetime.now(UTC)

    created = client.post(
        "/api/v1/exams",
        json={
            "paper_id": paper_id,
            "name": "M8 生命周期考试",
            "start_at": (now + timedelta(minutes=10)).isoformat(),
            "end_at": (now + timedelta(minutes=70)).isoformat(),
        },
        headers=_teacher_headers(),
    ).json()["data"]
    exam_id = created["id"]
    assert created["status"] == "CREATED"

    updated = client.put(
        f"/api/v1/exams/{exam_id}",
        json={
            "name": "M8 生命周期考试（改）",
            "start_at": (now + timedelta(minutes=10)).isoformat(),
            "end_at": (now + timedelta(minutes=70)).isoformat(),
        },
        headers=_teacher_headers(),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "M8 生命周期考试（改）"

    no_participant = client.post(f"/api/v1/exams/{exam_id}/start", headers=_teacher_headers())
    assert no_participant.status_code == 409

    assert (
        client.put(
            f"/api/v1/exams/{exam_id}/participants",
            json={"student_ids": [student_id]},
            headers=_teacher_headers(),
        ).status_code
        == 200
    )
    moved = client.put(
        f"/api/v1/exams/{exam_id}",
        json={
            "name": "M8 生命周期考试（改）",
            "start_at": (now - timedelta(minutes=5)).isoformat(),
            "end_at": (now + timedelta(minutes=55)).isoformat(),
        },
        headers=_teacher_headers(),
    )
    assert moved.status_code == 200, moved.text
    started = client.post(f"/api/v1/exams/{exam_id}/start", headers=_teacher_headers())
    assert started.status_code == 200, started.text
    assert started.json()["data"]["status"] == "ONGOING"
    assert (
        client.post(f"/api/v1/exams/{exam_id}/start", headers=_teacher_headers()).status_code == 200
    )

    locked = client.put(
        f"/api/v1/exams/{exam_id}",
        json={"name": "开始后改名", "start_at": None, "end_at": None},
        headers=_teacher_headers(),
    )
    assert locked.status_code == 409

    student_paper = client.get(
        f"/api/v1/exams/{exam_id}/paper", headers=_student_headers(student_id)
    )
    assert student_paper.status_code == 200, student_paper.text

    finished = client.post(f"/api/v1/exams/{exam_id}/finish", headers=_teacher_headers())
    assert finished.status_code == 200, finished.text
    assert finished.json()["data"]["status"] == "FINISHED"
    assert (
        client.post(f"/api/v1/exams/{exam_id}/finish", headers=_teacher_headers()).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/exams/{exam_id}/start", headers=_teacher_headers()).status_code == 409
    )
    after_finish = client.get(
        f"/api/v1/exams/{exam_id}/paper", headers=_student_headers(student_id)
    )
    assert after_finish.status_code == 409
    submit_after_finish = client.post(
        f"/api/v1/exams/{exam_id}/submit",
        json={"answers": [{"question_id": question_id, "answer": "B"}]},
        headers=_student_headers(student_id),
    )
    assert submit_after_finish.status_code == 409

    assert client.delete(f"/api/v1/exams/{exam_id}", headers=_teacher_headers()).status_code == 409

    other = client.post(
        "/api/v1/exams",
        json={
            "paper_id": paper_id,
            "name": "M8 可删除考试",
            "start_at": (now + timedelta(minutes=10)).isoformat(),
            "end_at": (now + timedelta(minutes=70)).isoformat(),
        },
        headers=_teacher_headers(),
    ).json()["data"]
    assert (
        client.delete(f"/api/v1/exams/{other['id']}", headers=_teacher_headers()).status_code == 200
    )
    assert client.get(f"/api/v1/exams/{other['id']}", headers=_teacher_headers()).status_code == 404
