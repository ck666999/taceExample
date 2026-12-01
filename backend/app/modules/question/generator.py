"""AI 出题任务：生成、Schema 校验、入库与任务回写。

未配置 ``model_base_url`` 时使用离线模板生成器（与网关 MockProvider 同思路），
保证出题链路在模型采购前可端到端验证；配置后统一走 ModelGateway。
"""

from __future__ import annotations

import json
import random
from datetime import datetime
from typing import Any
from uuid import uuid4

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.schemas import TaskRef
from app.modules.platform import task_service
from app.modules.platform.gateway import HTTPProvider, ModelGateway
from app.modules.platform.models import AiTask
from app.modules.question.repository import QuestionRepository
from app.modules.question.schemas import (
    OptionIn,
    QuestionCreate,
    QuestionGenerateRequest,
    QuestionSource,
    QuestionType,
)
from app.modules.question.service import QuestionService
from app.shared.idempotency import IdempotencyGuard

_OFFLINE_TYPES = {QuestionType.CALC, QuestionType.FILL, QuestionType.SINGLE}


def _build_gateway() -> ModelGateway:
    model = settings.model_default or "default"
    provider = HTTPProvider(settings.model_base_url, settings.model_api_key)
    return ModelGateway(providers={model: provider}, default_models=(model,))


async def _gateway_drafts(payload: QuestionGenerateRequest) -> list[QuestionCreate]:
    gateway = _build_gateway()
    instruction = json.dumps(
        {
            "task": "生成题目，只返回 JSON 数组",
            "count": payload.count,
            "grade": payload.grade,
            "subject": payload.subject,
            "type": payload.type.value,
            "difficulty": payload.difficulty,
            "kp_ids": payload.kp_ids,
            "schema": "每项含 stem/answer/analysis/options[{key,content,is_correct}]",
        },
        ensure_ascii=False,
    )
    response = await gateway.chat(
        "question",
        [
            {"role": "system", "content": "你是教研出题助手，仅输出 JSON，不要解释。"},
            {"role": "user", "content": instruction},
        ],
    )
    try:
        items = json.loads(response.text)
    except json.JSONDecodeError as exc:
        raise AppError(ErrorCode.UPSTREAM, "模型返回不是合法 JSON") from exc
    if not isinstance(items, list):
        raise AppError(ErrorCode.UPSTREAM, "模型返回结构不是数组")

    drafts: list[QuestionCreate] = []
    for item in items[: payload.count]:
        drafts.append(
            QuestionCreate(
                stem=item["stem"],
                answer=str(item["answer"]),
                analysis=item.get("analysis"),
                grade=payload.grade,
                subject=payload.subject,
                type=item.get("type", payload.type.value),
                difficulty=item.get("difficulty", payload.difficulty),
                options=[OptionIn(**option) for option in item.get("options", [])],
                kp_ids=item.get("kp_ids", payload.kp_ids),
            )
        )
    return drafts


def _calc_draft(payload: QuestionGenerateRequest, rng: random.Random) -> QuestionCreate | None:
    a = rng.randint(2, 9)
    x = rng.randint(2, 12)
    b = rng.randint(1, 15)
    return QuestionCreate(
        stem=f"解方程：{a}x + {b} = {a * x + b}",
        answer=f"x={x}",
        analysis=f"移项得 {a}x = {a * x + b} - {b} = {a * x}，两边同除以 {a}，得 x={x}。",
        grade=payload.grade,
        subject=payload.subject,
        type=QuestionType.CALC,
        difficulty=payload.difficulty,
        kp_ids=payload.kp_ids,
    )


def _fill_draft(payload: QuestionGenerateRequest, rng: random.Random) -> QuestionCreate | None:
    angle = rng.randint(10, 80)
    return QuestionCreate(
        stem=f"一个角是 {angle}°，它的余角是多少度？",
        answer=f"{90 - angle}°",
        analysis=f"互为余角的两个角之和为 90°，90° - {angle}° = {90 - angle}°。",
        grade=payload.grade,
        subject=payload.subject,
        type=QuestionType.FILL,
        difficulty=payload.difficulty,
        kp_ids=payload.kp_ids,
    )


def _single_draft(payload: QuestionGenerateRequest, rng: random.Random) -> QuestionCreate | None:
    a = rng.randint(2, 9)
    x = rng.randint(2, 12)
    b = rng.randint(1, 15)
    distractors = {x + delta for delta in (-2, -1, 1, 2) if x + delta >= 0}
    wrong = sorted(rng.sample(sorted(distractors), 3))
    values = wrong + [x]
    rng.shuffle(values)
    keys = ["A", "B", "C", "D"]
    options = [
        OptionIn(key=key, content=str(value), is_correct=value == x)
        for key, value in zip(keys, values, strict=True)
    ]
    correct_key = next(option.key for option in options if option.is_correct)
    return QuestionCreate(
        stem=f"若 {a}x + {b} = {a * x + b}，则 x 的值为（ ）",
        answer=correct_key,
        analysis=f"移项得 {a}x = {a * x}，两边同除以 {a}，得 x={x}。",
        grade=payload.grade,
        subject=payload.subject,
        type=QuestionType.SINGLE,
        difficulty=payload.difficulty,
        options=options,
        kp_ids=payload.kp_ids,
    )


def _offline_drafts(payload: QuestionGenerateRequest, seed: int) -> list[QuestionCreate]:
    if payload.type not in _OFFLINE_TYPES:
        raise AppError(
            ErrorCode.BAD_REQUEST,
            f"离线出题暂不支持题型 {payload.type.value}，请配置模型服务",
        )
    builder = {
        QuestionType.CALC: _calc_draft,
        QuestionType.FILL: _fill_draft,
        QuestionType.SINGLE: _single_draft,
    }[payload.type]

    rng = random.Random(seed)  # noqa: S311 - 出题模板无需密码学随机
    drafts: list[QuestionCreate] = []
    seen: set[str] = set()
    attempts = 0
    while len(drafts) < payload.count:
        attempts += 1
        if attempts > payload.count * 50:
            raise AppError(ErrorCode.INTERNAL, "离线出题生成重复过多")
        draft = builder(payload, rng)
        if draft is None or draft.stem in seen:
            continue
        seen.add(draft.stem)
        drafts.append(draft)
    return drafts


async def run_generate(
    session: Any,
    task: AiTask,
    *,
    tenant_id: int,
    created_by: int | None,
    repo: QuestionRepository,
    guard: IdempotencyGuard | None = None,
) -> None:
    task.status = "RUNNING"
    task.started_at = datetime.now()
    await session.commit()

    created_ids: list[int] = []
    try:
        payload = QuestionGenerateRequest.model_validate(task.payload_json or {})
        if settings.model_base_url:
            drafts = await _gateway_drafts(payload)
        else:
            drafts = _offline_drafts(payload, seed=task.id)

        service = QuestionService(repo, guard)
        for draft in drafts:
            question = await service.create(
                tenant_id,
                draft,
                created_by or 0,
                source=QuestionSource.AI,
                commit=False,
            )
            created_ids.append(question.id)
    except Exception as exc:  # noqa: BLE001 - 任务失败需落库错误信息
        await session.rollback()
        task.status = "FAILED"
        task.error_msg = str(getattr(exc, "message", exc))[:512]
    else:
        task.status = "SUCCESS"
        task.result_json = {"created": len(created_ids), "question_ids": created_ids}
    task.finished_at = datetime.now()
    await session.commit()


async def start_generate(
    session: Any,
    *,
    tenant_id: int,
    created_by: int | None,
    payload: QuestionGenerateRequest,
    idempotency_key: str | None = None,
    repo: QuestionRepository,
    guard: IdempotencyGuard | None = None,
) -> TaskRef:
    if not payload.kp_ids:
        raise AppError(ErrorCode.BAD_REQUEST, "AI 出题必须指定知识点")
    if payload.mode.value == "FILE" and payload.file_id is None:
        raise AppError(ErrorCode.BAD_REQUEST, "mode=FILE 时必须提供 file_id")

    task = await task_service.create_task(
        session,
        tenant_id=tenant_id,
        biz_type="QUESTION_GENERATE",
        biz_key=idempotency_key or f"generate-{uuid4().hex}",
        payload=payload.model_dump(mode="json"),
        created_by=created_by,
    )
    if task.status in {"PENDING", "RUNNING"}:
        await run_generate(
            session,
            task,
            tenant_id=tenant_id,
            created_by=created_by,
            repo=repo,
            guard=guard,
        )
    return TaskRef(task_id=task.id, status=task.status)
