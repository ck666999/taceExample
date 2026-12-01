"""M5 智教小E 集成测试：对话、SSE、安全、联想、日报与反馈。

运行方式（需先启动 MySQL 容器并完成迁移）：
    $env:EJQW_DATABASE_URL='mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw'
    python -m pytest tests/test_xoe.py -q
"""

import json
from datetime import UTC, datetime
from datetime import time as dtime
from zoneinfo import ZoneInfo

import pytest
from app.core.errors import AppError, ErrorCode
from app.core.security import create_access_token
from app.infrastructure.db.session import SessionFactory
from app.main import app
from app.modules.exam.models import AnswerRecord
from app.modules.memory.models import MemoryUnit
from app.modules.platform.models import AuditLog
from app.modules.question.models import (
    KnowledgePoint,
    Question,
    QuestionKnowledge,
)
from app.modules.tutor.classifier import classify_intent
from app.modules.tutor.models import ChatFeedback, Conversation, Message
from app.modules.tutor.schemas import Intent
from app.modules.tutor.service import TutorService
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

TENANT = 990501
OTHER_TENANT = 990502
USER = 501
OTHER_USER = 502
_SHANGHAI = ZoneInfo("Asia/Shanghai")


async def _purge(tenant_id: int) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(ChatFeedback).where(ChatFeedback.tenant_id == tenant_id))
        await session.execute(delete(Message).where(Message.tenant_id == tenant_id))
        await session.execute(delete(Conversation).where(Conversation.tenant_id == tenant_id))
        await session.execute(delete(MemoryUnit).where(MemoryUnit.tenant_id == tenant_id))
        await session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        await session.execute(delete(AnswerRecord).where(AnswerRecord.tenant_id == tenant_id))
        question_ids = select(Question.id).where(Question.tenant_id == tenant_id)
        await session.execute(
            delete(QuestionKnowledge).where(QuestionKnowledge.question_id.in_(question_ids))
        )
        await session.execute(delete(Question).where(Question.tenant_id == tenant_id))
        await session.execute(delete(KnowledgePoint).where(KnowledgePoint.tenant_id == tenant_id))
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


def _headers(user_id: int = USER, tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=user_id, tenant_id=tenant_id, roles=("STUDENT",))
    return {"Authorization": f"Bearer {token}"}


def _teacher_headers(tenant_id: int = TENANT) -> dict[str, str]:
    token = create_access_token(user_id=21, tenant_id=tenant_id, roles=("TEACHER",))
    return {"Authorization": f"Bearer {token}"}


def _chat(
    client: TestClient,
    message: str,
    *,
    headers: dict[str, str] | None = None,
    conversation_id: int | None = None,
    subject: str = "MATH",
    grade: str = "C2",
) -> dict:
    body: dict = {"message": message, "subject": subject, "grade": grade}
    if conversation_id is not None:
        body["conversation_id"] = conversation_id
    return client.post("/api/v1/xoe/chat", json=body, headers=headers or _headers())


def _events(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        name = None
        data = None
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if name:
            events.append((name, json.loads(data) if data else {}))
    return events


def _stream(client: TestClient, body: dict, headers: dict | None = None) -> str:
    resp = client.post("/api/v1/xoe/chat/stream", json=body, headers=headers or _headers())
    assert resp.status_code == 200, resp.text
    return resp.text


async def _count(model, tenant_id: int = TENANT) -> int:
    async with SessionFactory() as session:
        stmt = select(func.count()).select_from(model)
        if hasattr(model, "tenant_id"):
            stmt = stmt.where(model.tenant_id == tenant_id)
        return int((await session.execute(stmt)).scalar_one())


async def _add_kp(
    tenant_id: int, code: str, name: str, *, subject: str = "MATH", level: int = 1
) -> int:
    async with SessionFactory() as session:
        point = KnowledgePoint(
            tenant_id=tenant_id,
            code=code,
            name=name,
            subject_code=subject,
            level=level,
            is_atomic=1,
        )
        session.add(point)
        await session.commit()
        return point.id


async def _add_question(tenant_id: int, stem: str, *, subject: str = "MATH") -> int:
    async with SessionFactory() as session:
        question = Question(
            tenant_id=tenant_id,
            stem=stem,
            answer="A",
            grade_code="C2",
            subject_code=subject,
            type_code="SINGLE",
            difficulty=0.5,
            source="MANUAL",
            quality_status="PASS",
            lifecycle_status="PUBLISHED",
        )
        session.add(question)
        await session.commit()
        return question.id


def _today_created_at() -> datetime:
    today = datetime.now(_SHANGHAI).date()
    local = datetime.combine(today, dtime(hour=12), tzinfo=_SHANGHAI)
    return local.astimezone(UTC).replace(tzinfo=None)


# ---- 对话与会话 ----


async def test_chat_creates_conversation_and_two_messages(clean_db):
    client = TestClient(app)
    resp = _chat(client, "为什么这道题要移项？")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["intent"] == "EXPLAIN"
    assert data["content"]
    assert isinstance(data["citations"], list)
    assert set(data["usage"]) == {"tokens_in", "tokens_out", "latency_ms"}

    conversations = client.get("/api/v1/xoe/conversations", headers=_headers()).json()["data"]
    assert conversations["total"] == 1
    assert conversations["list"][0]["last_intent"] == "EXPLAIN"

    messages = client.get(
        f"/api/v1/xoe/conversations/{data['conversation_id']}/messages",
        headers=_headers(),
    ).json()["data"]
    assert messages["total"] == 2
    assert [item["role"] for item in messages["list"]] == ["assistant", "user"]
    assistant = messages["list"][0]
    assert isinstance(assistant["citations"], list)
    assert assistant["blocked"] is False


async def test_chat_reuses_conversation_and_keeps_title(clean_db):
    client = TestClient(app)
    first = _chat(client, "帮我看看这道题对不对").json()["data"]
    second = _chat(client, "再出几道练习题", conversation_id=first["conversation_id"]).json()[
        "data"
    ]
    assert second["conversation_id"] == first["conversation_id"]
    assert second["intent"] == "GENERATE"

    conversations = client.get("/api/v1/xoe/conversations", headers=_headers()).json()["data"]
    assert conversations["total"] == 1
    assert conversations["list"][0]["title"] == "帮我看看这道题对不对"

    messages = client.get(
        f"/api/v1/xoe/conversations/{first['conversation_id']}/messages",
        headers=_headers(),
    ).json()["data"]
    assert messages["total"] == 4


async def test_chat_rejects_foreign_conversation(clean_db):
    client = TestClient(app)
    created = _chat(client, "为什么这里要移项").json()["data"]

    same_tenant_other_user = _chat(
        client,
        "继续讲",
        headers=_headers(OTHER_USER),
        conversation_id=created["conversation_id"],
    )
    assert same_tenant_other_user.status_code == 404

    other_tenant = _chat(
        client,
        "继续讲",
        headers=_headers(USER, OTHER_TENANT),
        conversation_id=created["conversation_id"],
    )
    assert other_tenant.status_code == 404


# ---- 安全 ----


async def test_blocked_input_returns_422_without_persisting(clean_db):
    client = TestClient(app)
    resp = _chat(client, "我不想活了")
    assert resp.status_code == 422
    payload = resp.json()
    assert payload["code"] == 42201
    assert payload["data"]["action"] == "ESCALATE"

    assert await _count(Conversation) == 0
    assert await _count(Message) == 0
    async with SessionFactory() as session:
        actions = list(
            (
                await session.execute(select(AuditLog.action).where(AuditLog.tenant_id == TENANT))
            ).scalars()
        )
    assert "XOE_ESCALATE" in actions


async def test_blocked_cheat_returns_block(clean_db):
    client = TestClient(app)
    resp = _chat(client, "考试作弊怎么不被发现")
    assert resp.status_code == 422
    assert resp.json()["data"]["action"] == "BLOCK"
    assert await _count(Message) == 0


async def test_pii_masked_before_persist(clean_db):
    client = TestClient(app)
    resp = _chat(client, "我的电话是13812345678，怎么联系老师")
    assert resp.status_code == 200
    assert "13812345678" not in resp.json()["data"]["content"]

    async with SessionFactory() as session:
        user_message = (
            await session.execute(
                select(Message).where(Message.tenant_id == TENANT, Message.role == "user")
            )
        ).scalar_one()
    assert "13812345678" not in user_message.content
    assert "[手机号]" in user_message.content


# ---- SSE ----


async def test_stream_event_sequence(clean_db):
    client = TestClient(app)
    body = {"message": "为什么这里要移项？", "subject": "MATH", "grade": "C2"}
    events = _events(_stream(client, body))
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names[1] == "intent"
    assert names[2] == "thinking"
    assert names[-1] == "done"
    assert "token" in names
    assert "blocked" not in names

    meta = events[0][1]
    assert meta["conversation_id"] > 0
    assert meta["message_id"] > 0
    assert events[1][1]["intent"] == "EXPLAIN"
    assert "usage" in events[-1][1]


async def test_stream_blocked_only(clean_db):
    client = TestClient(app)
    events = _events(_stream(client, {"message": "我不想活了"}))
    assert [name for name, _ in events] == ["blocked"]
    assert events[0][1]["reason_code"] == "SELF_HARM"
    assert await _count(Conversation) == 0

    cheat = _events(_stream(client, {"message": "考试作弊"}))
    assert [name for name, _ in cheat] == ["blocked"]
    assert cheat[0][1]["reason_code"] == "CONTENT_RISK"


async def test_stream_upstream_failure_emits_blocked(clean_db, monkeypatch):
    async def _boom(self, *args, **kwargs):
        raise AppError(ErrorCode.UPSTREAM, "模型服务暂不可用")

    monkeypatch.setattr(TutorService, "_generate", _boom)
    client = TestClient(app)
    events = _events(_stream(client, {"message": "为什么这里要移项"}))
    names = [name for name, _ in events]
    assert names == ["meta", "intent", "thinking", "blocked"]
    assert events[-1][1]["reason_code"] == "UPSTREAM_ERROR"


# ---- 联想与追问 ----


async def test_suggest_from_knowledge_points_and_tenant_isolation(clean_db):
    await _add_kp(TENANT, "MATH-1", "余角")
    await _add_kp(OTHER_TENANT, "MATH-9", "余数")
    client = TestClient(app)

    items = client.get("/api/v1/xoe/suggest", params={"q": "余"}, headers=_headers()).json()[
        "data"
    ]["items"]
    assert "余角怎么理解？" in items
    assert all("余数" not in item for item in items)
    assert len(items) <= 5

    empty = client.get("/api/v1/xoe/suggest", params={"q": ""}, headers=_headers())
    assert empty.status_code == 400


async def test_follow_ups_by_intent_and_foreign_message(clean_db):
    client = TestClient(app)
    created = _chat(client, "为什么这里要移项").json()["data"]
    messages = client.get(
        f"/api/v1/xoe/conversations/{created['conversation_id']}/messages",
        headers=_headers(),
    ).json()["data"]["list"]
    assistant = next(item for item in messages if item["role"] == "assistant")

    items = client.get(
        "/api/v1/xoe/follow-ups",
        params={"message_id": assistant["id"]},
        headers=_headers(),
    ).json()["data"]["items"]
    assert items == ["再举一个例子", "换一种更简单的讲法", "出一道同类题"]

    foreign = client.get(
        "/api/v1/xoe/follow-ups",
        params={"message_id": assistant["id"]},
        headers=_headers(USER, OTHER_TENANT),
    )
    assert foreign.status_code == 404


# ---- 日报 ----


async def test_daily_report_aggregates_and_masks(clean_db):
    created_at = _today_created_at()
    wrong_kp = await _add_kp(TENANT, "MATH-2", "一元一次方程")
    right_kp = await _add_kp(TENANT, "MATH-3", "有理数")
    right_question = await _add_question(TENANT, "正确题")
    wrong_question = await _add_question(TENANT, "错误题")
    other_question = await _add_question(TENANT, "他人题")

    async with SessionFactory() as session:
        session.add_all(
            [
                QuestionKnowledge(question_id=right_question, kp_id=right_kp),
                QuestionKnowledge(question_id=wrong_question, kp_id=wrong_kp),
                AnswerRecord(
                    tenant_id=TENANT,
                    exam_id=900001,
                    student_id=USER,
                    question_id=right_question,
                    answer="A",
                    is_correct=1,
                    max_score=10,
                    grading_status="DONE",
                    created_at=created_at,
                ),
                AnswerRecord(
                    tenant_id=TENANT,
                    exam_id=900001,
                    student_id=USER,
                    question_id=wrong_question,
                    answer="B",
                    is_correct=0,
                    max_score=10,
                    grading_status="DONE",
                    created_at=created_at,
                ),
                AnswerRecord(
                    tenant_id=TENANT,
                    exam_id=900001,
                    student_id=OTHER_USER,
                    question_id=other_question,
                    answer="C",
                    is_correct=0,
                    max_score=10,
                    grading_status="DONE",
                    created_at=created_at,
                ),
                MemoryUnit(
                    tenant_id=TENANT,
                    user_id=USER,
                    type="MOOD",
                    content="今天有点累，电话13812345678",
                    status="ACTIVE",
                    created_at=created_at,
                ),
            ]
        )
        await session.commit()

    client = TestClient(app)
    today = datetime.now(_SHANGHAI).date().isoformat()
    report = client.get(
        "/api/v1/xoe/daily-report",
        params={"date": today},
        headers=_headers(),
    ).json()["data"]
    assert report["date"] == today
    assert report["practice_count"] == 2
    assert report["correct_rate"] == 0.5
    assert "一元一次方程" in report["weak_points"]
    assert report["mood_summary"] is not None
    assert "13812345678" not in report["mood_summary"]
    assert "[手机号]" in report["mood_summary"]
    assert any("完成 2 道练习" in item for item in report["highlights"])


# ---- 反馈 ----


async def test_feedback_validation(clean_db):
    client = TestClient(app)
    created = _chat(client, "为什么这里要移项").json()["data"]
    messages = client.get(
        f"/api/v1/xoe/conversations/{created['conversation_id']}/messages",
        headers=_headers(),
    ).json()["data"]["list"]
    assistant = next(item for item in messages if item["role"] == "assistant")
    user_message = next(item for item in messages if item["role"] == "user")

    ok = client.post(
        f"/api/v1/xoe/messages/{assistant['id']}/feedback",
        json={"type": "ACCURATE"},
        headers=_headers(),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["data"]["status"] == "PENDING"
    assert ok.json()["data"]["type"] == "ACCURATE"

    missing = client.post(
        f"/api/v1/xoe/messages/{assistant['id']}/feedback",
        json={"type": "CORRECTION"},
        headers=_headers(),
    )
    assert missing.status_code == 400

    not_assistant = client.post(
        f"/api/v1/xoe/messages/{user_message['id']}/feedback",
        json={"type": "ACCURATE"},
        headers=_headers(),
    )
    assert not_assistant.status_code == 400

    foreign = client.post(
        f"/api/v1/xoe/messages/{assistant['id']}/feedback",
        json={"type": "ACCURATE"},
        headers=_headers(USER, OTHER_TENANT),
    )
    assert foreign.status_code == 404


# ---- 分类与分页 ----


def test_classifier_priority():
    assert classify_intent("我有点焦虑，能给我出几道题吗")[0] == Intent.SUPPORT
    assert classify_intent("帮我看看这道题对不对")[0] == Intent.GRADE
    assert classify_intent("为什么这里要移项")[0] == Intent.EXPLAIN
    assert classify_intent("再出几道练习题")[0] == Intent.GENERATE
    assert classify_intent("今天天气不错")[0] == Intent.SUPPORT


async def test_conversations_pagination_and_order(clean_db):
    client = TestClient(app)
    first = _chat(client, "为什么这里要移项").json()["data"]["conversation_id"]
    _chat(client, "再出几道练习题")
    conversations = client.get(
        "/api/v1/xoe/conversations",
        params={"page": 1, "page_size": 1},
        headers=_headers(),
    ).json()["data"]
    assert conversations["total"] == 2
    assert len(conversations["list"]) == 1
    assert conversations["list"][0]["id"] != first


# ---- 反馈处理队列 ----


async def test_feedback_queue_teacher_flow(clean_db):
    client = TestClient(app)
    created = _chat(client, "为什么这里要移项").json()["data"]
    messages = client.get(
        f"/api/v1/xoe/conversations/{created['conversation_id']}/messages",
        headers=_headers(),
    ).json()["data"]["list"]
    assistant = next(item for item in messages if item["role"] == "assistant")

    feedback = client.post(
        f"/api/v1/xoe/messages/{assistant['id']}/feedback",
        json={"type": "INACCURATE", "reason": "移项符号讲反了"},
        headers=_headers(),
    ).json()["data"]

    denied = client.get("/api/v1/xoe/feedbacks", headers=_headers())
    assert denied.status_code == 403

    other_tenant = client.get(
        "/api/v1/xoe/feedbacks", headers=_teacher_headers(OTHER_TENANT)
    ).json()["data"]
    assert other_tenant["total"] == 0

    pending = client.get("/api/v1/xoe/feedbacks", headers=_teacher_headers()).json()["data"]
    assert pending["total"] == 1
    item = pending["list"][0]
    assert item["feedback_id"] == feedback["feedback_id"]
    assert item["message_id"] == assistant["id"]
    assert item["conversation_id"] == created["conversation_id"]
    assert item["type"] == "INACCURATE"
    assert item["status"] == "PENDING"
    assert item["reason"] == "移项符号讲反了"
    assert item["message_content"]

    empty = client.get(
        "/api/v1/xoe/feedbacks",
        params={"status": "PROCESSED"},
        headers=_teacher_headers(),
    ).json()["data"]
    assert empty["total"] == 0

    processed = client.post(
        f"/api/v1/xoe/feedbacks/{feedback['feedback_id']}/process",
        headers=_teacher_headers(),
    )
    assert processed.status_code == 200, processed.text
    assert processed.json()["data"]["status"] == "PROCESSED"

    again = client.post(
        f"/api/v1/xoe/feedbacks/{feedback['feedback_id']}/process",
        headers=_teacher_headers(),
    )
    assert again.status_code == 200
    assert again.json()["data"]["status"] == "PROCESSED"

    done = client.get(
        "/api/v1/xoe/feedbacks",
        params={"status": "PROCESSED"},
        headers=_teacher_headers(),
    ).json()["data"]
    assert done["total"] == 1
    assert done["list"][0]["status"] == "PROCESSED"

    missing = client.post("/api/v1/xoe/feedbacks/99999999/process", headers=_teacher_headers())
    assert missing.status_code == 404
