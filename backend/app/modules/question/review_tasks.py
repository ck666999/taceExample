"""AI 审题与解析任务：模型输出校验、质量状态和分析回写。"""

from __future__ import annotations

import json
from datetime import datetime
from uuid import uuid4

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.schemas import TaskRef
from app.modules.platform import task_service
from app.modules.platform.gateway import HTTPProvider, ModelGateway
from app.modules.platform.models import AiTask
from app.modules.question.repository import QuestionRepository
from app.modules.question.schemas import QualityStatus, QuestionOut, ReviewIssue
from app.modules.question.service import QuestionService
from sqlalchemy.ext.asyncio import AsyncSession

_CATEGORIES = {"表述", "知识点", "难度", "答案"}


def _gateway() -> ModelGateway:
    model = settings.model_default or "default"
    return ModelGateway(
        providers={model: HTTPProvider(settings.model_base_url, settings.model_api_key)},
        default_models=(model,),
    )


def _json_object(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise AppError(ErrorCode.UPSTREAM, "模型输出不含 JSON 对象")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AppError(ErrorCode.UPSTREAM, "模型输出不是合法 JSON") from exc
    if not isinstance(data, dict):
        raise AppError(ErrorCode.UPSTREAM, "模型输出结构不是对象")
    return data


async def _offline_review(
    tenant_id: int, question: QuestionOut, repo: QuestionRepository
) -> list[ReviewIssue]:
    issues: list[ReviewIssue] = []
    if len(question.stem.strip()) < 5:
        issues.append(ReviewIssue(category="表述", suggestion="补充完整已知条件与作答要求"))
    if not question.kp_ids:
        issues.append(ReviewIssue(category="知识点", suggestion="绑定至少一个原子知识点"))
    if not 0 <= question.difficulty <= 1:
        issues.append(ReviewIssue(category="难度", suggestion="将难度校准到 0-1 区间"))
    if not question.answer.strip():
        issues.append(ReviewIssue(category="答案", suggestion="补充可核验的参考答案"))
    if await repo.exists_stem(tenant_id, question.stem.strip(), exclude_id=question.id):
        issues.append(ReviewIssue(category="表述", suggestion="存在相同题干，请改写或合并重复题"))
    return issues


async def _model_review(question: QuestionOut) -> list[ReviewIssue]:
    instruction = json.dumps(
        {
            "task": "审查题目质量，只返回 JSON 对象",
            "question": question.model_dump(mode="json"),
            "schema": {
                "issues": [{"category": "表述/知识点/难度/答案", "suggestion": "具体修改建议"}]
            },
        },
        ensure_ascii=False,
        default=str,
    )
    response = await _gateway().chat(
        "question",
        [
            {"role": "system", "content": "你是严谨的教研审题员，只输出 JSON。"},
            {"role": "user", "content": instruction},
        ],
        temperature=0.0,
    )
    raw_issues = _json_object(response.text).get("issues")
    if not isinstance(raw_issues, list):
        raise AppError(ErrorCode.UPSTREAM, "模型审题结果缺少 issues 数组")
    issues: list[ReviewIssue] = []
    for raw in raw_issues:
        if not isinstance(raw, dict):
            raise AppError(ErrorCode.UPSTREAM, "模型审题结果包含无效问题项")
        issue = ReviewIssue(
            category=str(raw.get("category", "")).strip(),
            suggestion=str(raw.get("suggestion", "")).strip(),
        )
        if issue.category not in _CATEGORIES or not issue.suggestion:
            raise AppError(ErrorCode.UPSTREAM, "审题结论必须包含有效问题类型与修改建议")
        issues.append(issue)
    return issues


async def run_review(
    session: AsyncSession,
    task: AiTask,
    *,
    tenant_id: int,
    question_id: int,
    repo: QuestionRepository,
) -> None:
    task.status = "RUNNING"
    task.started_at = datetime.now()
    await session.commit()
    try:
        question = await QuestionService(repo).get(tenant_id, question_id)
        issues = (
            await _model_review(question)
            if settings.model_base_url
            else await _offline_review(tenant_id, question, repo)
        )
        quality = QualityStatus.LOW if issues else QualityStatus.REVIEWING
        await repo.update_quality(tenant_id, question_id, quality.value)
        task.status = "SUCCESS"
        task.result_json = {
            "question_id": question_id,
            "quality_status": quality.value,
            "mode": "MODEL" if settings.model_base_url else "LOCAL_RULE",
            "issues": [issue.model_dump() for issue in issues],
        }
    except Exception as exc:  # noqa: BLE001 - 任务失败需保留错误信息
        await session.rollback()
        task.status = "FAILED"
        task.error_msg = str(getattr(exc, "message", exc))[:512]
    task.finished_at = datetime.now()
    await session.commit()


async def start_review(
    session: AsyncSession,
    *,
    tenant_id: int,
    question_id: int,
    created_by: int | None,
    repo: QuestionRepository,
) -> TaskRef:
    await QuestionService(repo).get(tenant_id, question_id)
    task = await task_service.create_task(
        session,
        tenant_id=tenant_id,
        biz_type="QUESTION_REVIEW",
        biz_key=f"review-{question_id}-{uuid4().hex}",
        payload={"question_id": question_id},
        created_by=created_by,
    )
    await run_review(session, task, tenant_id=tenant_id, question_id=question_id, repo=repo)
    return TaskRef(task_id=task.id, status=task.status)


async def _generate_analysis(question: QuestionOut, names: list[str]) -> str:
    if settings.model_base_url:
        instruction = json.dumps(
            {
                "task": "生成题目解析，只返回 JSON 对象",
                "stem": question.stem,
                "answer": question.answer,
                "type": question.type.value,
                "knowledge_points": names,
                "schema": {"analysis": "解题思路、知识点分析与通俗步骤"},
            },
            ensure_ascii=False,
        )
        response = await _gateway().chat(
            "question",
            [
                {"role": "system", "content": "你是教研解析助手，只输出 JSON。"},
                {"role": "user", "content": instruction},
            ],
            temperature=0.2,
        )
        analysis = str(_json_object(response.text).get("analysis", "")).strip()
        if not analysis:
            raise AppError(ErrorCode.UPSTREAM, "模型未返回有效解析")
        return analysis
    knowledge = "、".join(names) or "本题知识点"
    return (
        f"【本地规则解析】知识点：{knowledge}。先梳理题干中的已知条件与求解目标，"
        f"再按相关概念逐步列式或推理，最后核对结果。参考答案：{question.answer}。"
    )


async def run_analysis(
    session: AsyncSession,
    task: AiTask,
    *,
    tenant_id: int,
    question_id: int,
    repo: QuestionRepository,
) -> None:
    task.status = "RUNNING"
    task.started_at = datetime.now()
    await session.commit()
    try:
        question = await QuestionService(repo).get(tenant_id, question_id)
        if question.analysis and question.analysis.strip():
            raise AppError(ErrorCode.CONFLICT, "题目已有解析，默认不覆盖")
        names = await repo.knowledge_names(tenant_id, question.kp_ids)
        analysis = await _generate_analysis(question, names)
        await repo.update_analysis(tenant_id, question_id, analysis)
        task.status = "SUCCESS"
        task.result_json = {"question_id": question_id, "analysis": analysis}
    except Exception as exc:  # noqa: BLE001 - 任务失败需保留错误信息
        await session.rollback()
        task.status = "FAILED"
        task.error_msg = str(getattr(exc, "message", exc))[:512]
    task.finished_at = datetime.now()
    await session.commit()


async def start_analysis(
    session: AsyncSession,
    *,
    tenant_id: int,
    question_id: int,
    created_by: int | None,
    repo: QuestionRepository,
) -> TaskRef:
    question = await QuestionService(repo).get(tenant_id, question_id)
    if question.analysis and question.analysis.strip():
        raise AppError(ErrorCode.CONFLICT, "题目已有解析，默认不覆盖")
    task = await task_service.create_task(
        session,
        tenant_id=tenant_id,
        biz_type="QUESTION_ANALYSIS",
        biz_key=f"analysis-{question_id}-{uuid4().hex}",
        payload={"question_id": question_id},
        created_by=created_by,
    )
    await run_analysis(session, task, tenant_id=tenant_id, question_id=question_id, repo=repo)
    return TaskRef(task_id=task.id, status=task.status)
