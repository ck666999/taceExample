"""阅卷应用服务：规则判分、rubric 置信度、分片任务、复核与成绩。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.schemas import Page
from app.modules.exam.models import AnswerRecord, Exam
from app.modules.grading.repository import GradingRepository
from app.modules.grading.schemas import (
    GradingTaskOut,
    GradingTaskStatus,
    KnowledgePointStat,
    MyScore,
    MyScoreQuestion,
    QuestionStat,
    Report,
    ReportStats,
    ReviewItem,
    ReviewQueue,
    RubricItem,
    ScoreBucket,
    ScoreRelease,
    ScoreRow,
    ScoreStatus,
    ScoreUpdateRequest,
)
from app.modules.platform import task_service
from app.modules.platform.gateway import HTTPProvider, ModelGateway
from openpyxl import Workbook
from sqlalchemy.ext.asyncio import AsyncSession

_OBJECTIVE_TYPES = frozenset({"SINGLE", "MULTI", "JUDGE", "FILL"})
_SUBJECTIVE_TYPES = frozenset({"SHORT", "CALC"})
_PASS_RATIO = 0.6
_SUBJECTIVE_CREDIT_RATIO = 0.6
_PENDING_STATUSES = frozenset({"PENDING", "NEEDS_REVIEW"})
_SCORE_BUCKETS: tuple[tuple[str, float, float | None], ...] = (
    ("0-59%", 0.0, 0.6),
    ("60-69%", 0.6, 0.7),
    ("70-79%", 0.7, 0.8),
    ("80-89%", 0.8, 0.9),
    ("90-100%", 0.9, None),
)
_JUDGE_TRUE = frozenset({"T", "TRUE", "1", "√", "对", "正确"})
_JUDGE_FALSE = frozenset({"F", "FALSE", "0", "×", "X", "错", "错误"})


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _confidence(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.001"))


def _type_of(snapshot: dict[str, Any] | None) -> str:
    return str((snapshot or {}).get("type", "SINGLE")).upper()


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", value or "").casefold()


def _multi_set(value: str) -> frozenset[str]:
    return frozenset(re.findall(r"[A-Z]", (value or "").upper()))


def _judge_value(value: str) -> bool | None:
    raw = (value or "").strip().upper()
    if raw in _JUDGE_TRUE:
        return True
    if raw in _JUDGE_FALSE:
        return False
    return None


def _fill_candidates(expected: str) -> set[str]:
    parts = re.split(r"[|/]", expected or "")
    values = {_normalize_text(part) for part in parts if part.strip()}
    return values or {_normalize_text(expected)}


def _rule_correct(question_type: str, expected: str, actual: str) -> bool:
    if not actual.strip():
        return False
    if question_type == "MULTI":
        return _multi_set(expected) == _multi_set(actual)
    if question_type == "JUDGE":
        left, right = _judge_value(expected), _judge_value(actual)
        if left is not None and right is not None:
            return left is right
        return expected.strip().upper() == actual.strip().upper()
    if question_type == "FILL":
        return _normalize_text(actual) in _fill_candidates(expected)
    return expected.strip().upper() == actual.strip().upper()


def _default_rubric(snapshot: dict[str, Any] | None, max_score: float) -> list[dict[str, Any]]:
    configured = (snapshot or {}).get("rubric")
    if isinstance(configured, list) and configured:
        items: list[dict[str, Any]] = []
        for raw in configured:
            if not isinstance(raw, dict):
                continue
            items.append(
                {
                    "item": str(raw.get("item", "得分点")),
                    "score": 0.0,
                    "max": float(raw.get("max", max_score)),
                    "reason": "",
                }
            )
        if items:
            return items
    return [
        {
            "item": "答案要点",
            "score": 0.0,
            "max": round(float(max_score), 2),
            "reason": "",
        }
    ]


def _rubric_items(raw: Any) -> list[RubricItem]:
    if not isinstance(raw, list):
        return []
    items: list[RubricItem] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            score = float(entry.get("score", 0))
            maximum = float(entry.get("max", 0))
        except (TypeError, ValueError):
            score, maximum = 0.0, 0.0
        items.append(
            RubricItem(
                item=str(entry.get("item", "得分点")),
                score=score,
                max=maximum,
                reason=str(entry.get("reason", "")),
            )
        )
    return items


def _parse_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\n?", "", raw).rstrip("`").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型输出不含 JSON 对象")
    data = json.loads(raw[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("模型输出 JSON 不是对象")
    return data


def _rubric_from_payload(raw: Any, max_score: float) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    items: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            item_score = float(entry.get("score", 0))
            item_max = float(entry.get("max", max_score))
        except (TypeError, ValueError):
            item_score, item_max = 0.0, max_score
        items.append(
            {
                "item": str(entry.get("item", "得分点")),
                "score": round(min(max(item_score, 0.0), max(item_max, 0.0)), 2),
                "max": round(max(item_max, 0.0), 2),
                "reason": str(entry.get("reason", "")),
            }
        )
    return items


@dataclass(frozen=True)
class _Decision:
    score: float
    confidence: float
    status: str
    rubric: list[dict[str, Any]] | None
    grader_type: str


class GradingService:
    def __init__(self, repo: GradingRepository, session: AsyncSession) -> None:
        self._repo = repo
        self._session = session

    async def _require_exam(self, tenant_id: int, exam_id: int) -> Exam:
        exam = await self._repo.get_exam(tenant_id, exam_id)
        if exam is None:
            raise AppError(ErrorCode.NOT_FOUND, "考试不存在")
        return exam

    # ---- 触发阅卷与进度 ----

    async def start_grading(
        self, tenant_id: int, exam_id: int, operator_id: int | None = None
    ) -> GradingTaskOut:
        exam = await self._require_exam(tenant_id, exam_id)
        if await self._repo.count_answers(tenant_id, exam_id) == 0:
            raise AppError(ErrorCode.CONFLICT, "暂无答卷，无法阅卷")

        task = await task_service.create_task(
            self._session,
            tenant_id=tenant_id,
            biz_type="GRADING",
            biz_key=f"exam:{exam_id}",
            payload={"exam_id": exam_id},
            created_by=operator_id,
        )
        if task.status == "RUNNING":
            raise AppError(ErrorCode.CONFLICT, "阅卷正在进行中")
        task.status = "RUNNING"
        task.started_at = _now()
        task.error_msg = None
        await self._session.commit()

        paper_rows = await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        existing = {row.question_id: row for row in await self._repo.list_tasks(tenant_id, exam_id)}
        total_failed = 0
        try:
            for paper_row in paper_rows:
                total_failed += await self._run_shard(tenant_id, exam_id, paper_row, existing)
            for row in await self._repo.list_score_rows(tenant_id, exam_id):
                if row.submitted_at is not None:
                    await self._repo.recompute_total(tenant_id, exam_id, row.student_id)
            # 阅卷完成只结束阅卷，成绩需教师显式发布后才置 GRADED
            if exam.status != "GRADED":
                await self._repo.set_exam_status(tenant_id, exam_id, "FINISHED", exam.graded_at)
        except Exception as exc:
            task.status = "FAILED"
            task.error_msg = str(getattr(exc, "message", exc))[:512]
            task.finished_at = _now()
            await self._session.commit()
            raise

        task.status = "FAILED" if total_failed else "SUCCESS"
        task.error_msg = f"{total_failed} 份答卷判分失败" if total_failed else None
        task.finished_at = _now()
        await self._session.commit()
        return await self.get_progress(tenant_id, exam_id)

    async def _run_shard(
        self,
        tenant_id: int,
        exam_id: int,
        paper_row: Any,
        existing: dict[int, Any],
    ) -> int:
        answers = await self._repo.list_question_answers(tenant_id, exam_id, paper_row.question_id)
        shard = existing.get(paper_row.question_id)
        if shard is not None and shard.status == "SUCCESS":
            return 0
        if shard is None:
            shard = await self._repo.ensure_task(
                tenant_id, exam_id, paper_row.question_id, 0, len(answers)
            )
        await self._repo.update_task(
            tenant_id,
            shard.id,
            status="RUNNING",
            total_cnt=len(answers),
            done_cnt=0,
            failed_cnt=0,
            error_msg=None,
            started_at=_now(),
        )
        await self._repo.commit()

        done = failed = 0
        last_error: str | None = None
        for answer in answers:
            try:
                await self._grade_answer(tenant_id, paper_row, answer)
                done += 1
            except Exception as exc:  # noqa: BLE001 - 单份答卷失败不阻断分片
                failed += 1
                last_error = str(getattr(exc, "message", exc))[:512]

        await self._repo.update_task(
            tenant_id,
            shard.id,
            status="FAILED" if failed else "SUCCESS",
            done_cnt=done,
            failed_cnt=failed,
            error_msg=last_error,
            finished_at=_now(),
        )
        await self._repo.commit()
        return failed

    async def _grade_answer(self, tenant_id: int, paper_row: Any, answer: AnswerRecord) -> None:
        if answer.grading_status == "REVIEWED":
            return
        snapshot = paper_row.snapshot or {}
        question_type = _type_of(snapshot)
        max_score = float(answer.max_score or paper_row.score)
        text = (answer.answer or "").strip()

        if not text:
            await self._repo.update_answer_auto(
                tenant_id,
                answer.id,
                score=_money(0),
                is_correct=0,
                confidence=_confidence(1.0),
                grading_status="DONE",
                grader_type="RULE",
                rubric_json=None,
            )
            return

        if question_type in _OBJECTIVE_TYPES:
            correct = _rule_correct(question_type, str(snapshot.get("answer", "")), text)
            await self._repo.update_answer_auto(
                tenant_id,
                answer.id,
                score=_money(max_score if correct else 0),
                is_correct=1 if correct else 0,
                confidence=_confidence(1.0),
                grading_status="DONE",
                grader_type="RULE",
                rubric_json=None,
            )
            return

        decision = await self._grade_subjective(tenant_id, snapshot, text, max_score)
        await self._repo.update_answer_auto(
            tenant_id,
            answer.id,
            score=_money(decision.score),
            is_correct=None,
            confidence=_confidence(decision.confidence),
            grading_status=decision.status,
            grader_type=decision.grader_type,
            rubric_json=decision.rubric,
        )

    async def _grade_subjective(
        self, tenant_id: int, snapshot: dict[str, Any], text: str, max_score: float
    ) -> _Decision:
        rubric = _default_rubric(snapshot, max_score)
        if not settings.model_base_url:
            # 模型未接入：不伪造分数，全部低置信进入人工复核
            return _Decision(0.0, 0.0, "NEEDS_REVIEW", rubric, "AI")

        threshold = float(settings.grading_low_confidence)
        instruction = json.dumps(
            {
                "task": "批改主观题，只返回 JSON 对象",
                "stem": snapshot.get("stem", ""),
                "reference_answer": snapshot.get("answer", ""),
                "student_answer": text,
                "max_score": max_score,
                "schema": {
                    "score": "0..max_score",
                    "confidence": "0..1",
                    "rubric": [{"item": "得分点", "score": 0, "max": 0, "reason": ""}],
                },
            },
            ensure_ascii=False,
        )
        try:
            gateway = ModelGateway(
                providers={
                    settings.model_default or "default": HTTPProvider(
                        settings.model_base_url, settings.model_api_key
                    )
                },
                default_models=(settings.model_default or "default",),
            )
            response = await gateway.chat(
                "grading",
                [
                    {
                        "role": "system",
                        "content": "你是严谨的阅卷助手，按 rubric 分项打分，只输出 JSON。",
                    },
                    {"role": "user", "content": instruction},
                ],
                temperature=0.0,
                max_tokens=800,
                tenant_id=tenant_id,
            )
            data = _parse_json_object(response.text)
            score = min(max(float(data.get("score", 0)), 0.0), max_score)
            confidence = min(max(float(data.get("confidence", 0)), 0.0), 1.0)
            items = _rubric_from_payload(data.get("rubric"), max_score) or rubric
            status = "DONE" if confidence >= threshold else "NEEDS_REVIEW"
            return _Decision(score, confidence, status, items, "AI")
        except Exception as exc:  # noqa: BLE001 - 上游异常统一降级为待复核
            reason = f"模型判分失败，待人工复核：{str(exc)[:80]}"
            fallback = [
                {
                    "item": "答案要点",
                    "score": 0.0,
                    "max": round(float(max_score), 2),
                    "reason": reason,
                }
            ]
            return _Decision(0.0, 0.0, "NEEDS_REVIEW", fallback, "AI")

    async def get_progress(self, tenant_id: int, exam_id: int) -> GradingTaskOut:
        await self._require_exam(tenant_id, exam_id)
        tasks = await self._repo.list_tasks(tenant_id, exam_id)
        ai_task = await self._repo.get_ai_task(tenant_id, f"exam:{exam_id}")
        total = sum(int(task.total_cnt or 0) for task in tasks)
        done = sum(int(task.done_cnt or 0) for task in tasks)
        failed = sum(int(task.failed_cnt or 0) for task in tasks)
        statuses = {task.status for task in tasks}
        if "RUNNING" in statuses:
            status = "RUNNING"
        elif "PENDING" in statuses:
            status = "PENDING"
        elif "FAILED" in statuses:
            status = "FAILED"
        elif tasks:
            status = "SUCCESS"
        else:
            status = "PENDING"
        return GradingTaskOut(
            task_id=ai_task.id if ai_task else 0,
            exam_id=exam_id,
            status=GradingTaskStatus(status),
            total=total,
            done=done,
            failed=failed,
        )

    # ---- 复核与改分 ----

    def _review_item(
        self, answer: AnswerRecord, snapshot: dict[str, Any] | None = None
    ) -> ReviewItem:
        data = snapshot or {}
        return ReviewItem(
            answer_id=answer.id,
            question_id=answer.question_id,
            student_id=answer.student_id,
            stem=str(data.get("stem", "")),
            type=str(data.get("type", "")),
            answer=answer.answer or "",
            score=float(answer.score) if answer.score is not None else None,
            max_score=float(answer.max_score),
            confidence=float(answer.confidence) if answer.confidence is not None else None,
            needs_human=answer.grading_status == "NEEDS_REVIEW",
            rubric=_rubric_items(answer.rubric_json),
        )

    async def review_queue(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        page: int,
        page_size: int,
        question_id: int | None = None,
        student_id: int | None = None,
        max_confidence: float | None = None,
    ) -> ReviewQueue:
        exam = await self._require_exam(tenant_id, exam_id)
        snapshots = {
            row.question_id: row.snapshot or {}
            for row in await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        }
        rows, total = await self._repo.list_review_answers(
            tenant_id,
            exam_id,
            page=page,
            page_size=page_size,
            question_id=question_id,
            student_id=student_id,
            max_confidence=max_confidence,
        )
        return ReviewQueue(
            items=[self._review_item(row, snapshots.get(row.question_id)) for row in rows],
            total=total,
        )

    async def update_score(
        self,
        tenant_id: int,
        exam_id: int,
        answer_id: int,
        payload: ScoreUpdateRequest,
        operator_id: int,
    ) -> ReviewItem:
        exam = await self._require_exam(tenant_id, exam_id)
        answer = await self._repo.get_answer(tenant_id, exam_id, answer_id)
        if answer is None:
            raise AppError(ErrorCode.NOT_FOUND, "答卷不存在")

        reason = (payload.reason or "").strip()
        if not reason:
            raise AppError(ErrorCode.BAD_REQUEST, "改分必须填写理由")
        max_score = float(answer.max_score)
        score = float(payload.score)
        if score < 0 or score > max_score + 1e-9:
            raise AppError(ErrorCode.BAD_REQUEST, f"分数必须在 0-{max_score:g} 之间")

        paper_rows = {
            row.question_id: row
            for row in await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        }
        snapshot = (
            paper_rows[answer.question_id].snapshot if answer.question_id in paper_rows else None
        )
        question_type = _type_of(snapshot)
        is_correct: int | None = None
        if question_type in _OBJECTIVE_TYPES:
            is_correct = 1 if abs(score - max_score) < 1e-9 else 0

        before_score = answer.score
        await self._repo.update_answer_manual(
            tenant_id,
            answer_id,
            score=_money(score),
            is_correct=is_correct,
            grading_status="REVIEWED",
            reviewed_by=operator_id,
            reviewed_at=_now(),
        )
        await self._repo.add_review_log(
            tenant_id,
            answer_id=answer_id,
            before_score=before_score,
            after_score=_money(score),
            reason=reason,
            operator_id=operator_id,
        )
        await self._repo.recompute_total(tenant_id, exam_id, answer.student_id)
        await self._repo.commit()
        await self._session.refresh(answer)
        return self._review_item(answer, snapshot)

    # ---- 成绩发布 / 撤回 / 学生成绩单 ----

    async def publish_scores(self, tenant_id: int, exam_id: int) -> ScoreRelease:
        exam = await self._require_exam(tenant_id, exam_id)
        if exam.status == "GRADED":
            return ScoreRelease(exam_id=exam_id, status="GRADED", published=True)
        if exam.status != "FINISHED":
            raise AppError(ErrorCode.CONFLICT, "仅已结束的考试可以发布成绩")
        answers = await self._repo.list_exam_answers(tenant_id, exam_id)
        if not answers:
            raise AppError(ErrorCode.CONFLICT, "暂无答卷，无法发布成绩")
        pending = sum(1 for answer in answers if answer.grading_status in _PENDING_STATUSES)
        if pending:
            raise AppError(ErrorCode.CONFLICT, f"还有 {pending} 份答卷待阅或待复核")
        await self._repo.set_exam_status(tenant_id, exam_id, "GRADED", _now())
        await self._repo.commit()
        return ScoreRelease(exam_id=exam_id, status="GRADED", published=True)

    async def withdraw_scores(self, tenant_id: int, exam_id: int) -> ScoreRelease:
        exam = await self._require_exam(tenant_id, exam_id)
        if exam.status != "GRADED":
            raise AppError(ErrorCode.CONFLICT, "成绩尚未发布，无法撤回")
        await self._repo.set_exam_status(tenant_id, exam_id, "FINISHED", None)
        await self._repo.commit()
        return ScoreRelease(exam_id=exam_id, status="FINISHED", published=False)

    async def my_score(self, tenant_id: int, exam_id: int, student_id: int) -> MyScore:
        exam = await self._require_exam(tenant_id, exam_id)
        if exam.status != "GRADED":
            raise AppError(ErrorCode.CONFLICT, "成绩尚未发布")
        participant = await self._repo.get_participant(tenant_id, exam_id, student_id)
        if participant is None:
            raise AppError(ErrorCode.FORBIDDEN, "不在本场考试应考名单")
        if participant.submitted_at is None:
            raise AppError(ErrorCode.CONFLICT, "尚未交卷，暂无成绩")

        paper_rows = await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        answers = {
            answer.question_id: answer
            for answer in await self._repo.list_exam_answers(tenant_id, exam_id)
            if answer.student_id == student_id
        }
        questions: list[MyScoreQuestion] = []
        for row in paper_rows:
            snapshot = row.snapshot or {}
            record = answers.get(row.question_id)
            questions.append(
                MyScoreQuestion(
                    question_id=row.question_id,
                    sort_no=int(row.sort_no),
                    stem=str(snapshot.get("stem", "")),
                    type=str(snapshot.get("type", "")),
                    max_score=float(row.score),
                    score=float(record.score) if record and record.score is not None else 0,
                    answer=(record.answer or "") if record else "",
                    correct_answer=str(snapshot.get("answer", "")),
                    analysis=str(snapshot.get("analysis", "")),
                )
            )
        return MyScore(
            exam_id=exam_id,
            name=exam.name,
            total_score=(
                float(participant.total_score) if participant.total_score is not None else 0
            ),
            full_score=round(sum(float(row.score) for row in paper_rows), 2),
            questions=questions,
        )

    # ---- 报告 / 成绩 / 导出 ----

    async def report(self, tenant_id: int, exam_id: int) -> Report:
        exam = await self._require_exam(tenant_id, exam_id)
        if exam.status not in {"FINISHED", "GRADED"}:
            raise AppError(ErrorCode.CONFLICT, "阅卷尚未完成")
        paper_rows = await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        answers = await self._repo.list_exam_answers(tenant_id, exam_id)
        if any(answer.grading_status in _PENDING_STATUSES for answer in answers):
            raise AppError(ErrorCode.CONFLICT, "阅卷尚未完成")
        score_rows = await self._repo.list_score_rows(tenant_id, exam_id)
        submitted = [
            row
            for row in score_rows
            if row.submitted_at is not None and row.total_score is not None
        ]
        totals = [float(row.total_score) for row in submitted]
        paper_total = sum(float(row.score) for row in paper_rows)
        pass_line = paper_total * _PASS_RATIO
        stats = ReportStats(
            avg=round(sum(totals) / len(totals), 2) if totals else 0,
            max=round(max(totals), 2) if totals else 0,
            min=round(min(totals), 2) if totals else 0,
            pass_rate=(
                round(sum(1 for value in totals if value >= pass_line) / len(totals), 4)
                if totals
                else 0
            ),
        )

        grouped: dict[int, list[AnswerRecord]] = {}
        for answer in answers:
            grouped.setdefault(answer.question_id, []).append(answer)

        denominator = len(submitted)
        questions: list[QuestionStat] = []
        low_rate: list[tuple[float, int]] = []
        hit_map: dict[int, int] = {}
        avg_map: dict[int, float] = {}
        for row in paper_rows:
            max_score = float(row.score)
            records = grouped.get(row.question_id, [])
            if denominator:
                if _type_of(row.snapshot) in _OBJECTIVE_TYPES:
                    hits = sum(1 for record in records if record.is_correct == 1)
                else:
                    hits = sum(
                        1
                        for record in records
                        if record.score is not None
                        and float(record.score) >= max_score * _SUBJECTIVE_CREDIT_RATIO
                    )
                rate = round(hits / denominator, 4)
                avg_score = round(
                    sum(float(record.score or 0) for record in records) / denominator, 2
                )
            else:
                hits, rate, avg_score = 0, 0, 0
            hit_map[row.question_id] = hits
            avg_map[row.question_id] = avg_score
            questions.append(
                QuestionStat(
                    question_id=row.question_id,
                    correct_rate=rate,
                    avg_score=avg_score,
                )
            )
            if denominator and rate < 0.6:
                low_rate.append((rate, int(row.sort_no)))

        low_rate.sort()
        suggestions = [
            f"第 {sort_no} 题得分率 {rate:.0%}，建议加强相关知识点训练"
            for rate, sort_no in low_rate[:5]
        ]
        if not suggestions:
            suggestions = ["整体掌握良好，可适当安排拓展练习"]

        score_distribution = self._score_distribution(totals, paper_total)
        knowledge_points = await self._knowledge_point_stats(
            tenant_id, paper_rows, hit_map, avg_map, denominator
        )
        return Report(
            exam_id=exam_id,
            stats=stats,
            questions=questions,
            suggestions=suggestions,
            score_distribution=score_distribution,
            knowledge_points=knowledge_points,
        )

    def _score_distribution(self, totals: list[float], paper_total: float) -> list[ScoreBucket]:
        ratios = [value / paper_total for value in totals] if paper_total else []
        buckets: list[ScoreBucket] = []
        for label, lower, upper in _SCORE_BUCKETS:
            if upper is None:
                count = sum(1 for ratio in ratios if ratio >= lower)
            else:
                count = sum(1 for ratio in ratios if lower <= ratio < upper)
            buckets.append(
                ScoreBucket(
                    label=label,
                    min_score=round(lower * paper_total, 2),
                    max_score=round(paper_total if upper is None else upper * paper_total, 2),
                    count=count,
                    ratio=round(count / len(ratios), 4) if ratios else 0,
                )
            )
        return buckets

    async def _knowledge_point_stats(
        self,
        tenant_id: int,
        paper_rows: list[Any],
        hit_map: dict[int, int],
        avg_map: dict[int, float],
        denominator: int,
    ) -> list[KnowledgePointStat]:
        aggregates: dict[int, dict[str, float]] = {}
        for row in paper_rows:
            for raw_kp_id in (row.snapshot or {}).get("kp_ids") or []:
                try:
                    kp_id = int(raw_kp_id)
                except (TypeError, ValueError):
                    continue
                bucket = aggregates.setdefault(
                    kp_id, {"full": 0.0, "score": 0.0, "hits": 0.0, "count": 0.0}
                )
                bucket["full"] += float(row.score)
                bucket["score"] += avg_map.get(row.question_id, 0.0)
                bucket["hits"] += hit_map.get(row.question_id, 0)
                bucket["count"] += 1
        names = await self._repo.list_knowledge_names(tenant_id, list(aggregates))
        result = [
            KnowledgePointStat(
                kp_id=kp_id,
                name=names.get(kp_id, f"知识点 #{kp_id}"),
                correct_rate=(
                    round(bucket["hits"] / (denominator * bucket["count"]), 4)
                    if denominator and bucket["count"]
                    else 0
                ),
                avg_score=(round(bucket["score"] / denominator, 2) if denominator else 0),
                full_score=round(bucket["full"], 2),
            )
            for kp_id, bucket in aggregates.items()
        ]
        result.sort(key=lambda item: item.correct_rate)
        return result

    async def list_scores(
        self,
        tenant_id: int,
        exam_id: int,
        *,
        page: int,
        page_size: int,
        status_filter: str | None = None,
        keyword: str | None = None,
    ) -> Page[ScoreRow]:
        exam = await self._require_exam(tenant_id, exam_id)
        paper_rows = await self._repo.get_paper_questions(tenant_id, exam.paper_id)
        question_types = {row.question_id: _type_of(row.snapshot) for row in paper_rows}
        answers = await self._repo.list_exam_answers(tenant_id, exam_id)
        grouped: dict[int, list[AnswerRecord]] = {}
        for answer in answers:
            grouped.setdefault(answer.student_id, []).append(answer)

        items: list[ScoreRow] = []
        for row in await self._repo.list_score_rows(tenant_id, exam_id):
            records = grouped.get(row.student_id, [])
            objective: float | None = None
            subjective: float | None = None
            if row.submitted_at is None:
                status = ScoreStatus.PENDING
            else:
                objective = round(
                    sum(
                        float(record.score or 0)
                        for record in records
                        if question_types.get(record.question_id) in _OBJECTIVE_TYPES
                    ),
                    2,
                )
                subjective = round(
                    sum(
                        float(record.score or 0)
                        for record in records
                        if question_types.get(record.question_id) in _SUBJECTIVE_TYPES
                    ),
                    2,
                )
                statuses = {record.grading_status for record in records}
                if "PENDING" in statuses:
                    status = ScoreStatus.PENDING
                elif "NEEDS_REVIEW" in statuses:
                    status = ScoreStatus.REVIEWING
                else:
                    status = ScoreStatus.DONE
            items.append(
                ScoreRow(
                    student_id=row.student_id,
                    name=row.name,
                    total_score=(float(row.total_score) if row.total_score is not None else None),
                    objective_score=objective,
                    subjective_score=subjective,
                    status=status,
                )
            )

        start = (page - 1) * page_size
        if status_filter:
            wanted = status_filter.upper()
            items = [item for item in items if item.status.value == wanted]
        if keyword and keyword.strip():
            needle = keyword.strip()
            items = [item for item in items if needle in item.name]
        return Page(
            list=items[start : start + page_size],
            page=page,
            page_size=page_size,
            total=len(items),
        )

    async def export_scores(self, tenant_id: int, exam_id: int, fmt: str) -> tuple[str, bytes]:
        if (fmt or "").lower() != "xlsx":
            raise AppError(ErrorCode.BAD_REQUEST, "仅支持 xlsx 格式")
        page = await self.list_scores(tenant_id, exam_id, page=1, page_size=100000)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "成绩"
        sheet.append(
            [
                "student_id",
                "name",
                "total_score",
                "objective_score",
                "subjective_score",
                "status",
            ]
        )
        for row in page.items:
            sheet.append(
                [
                    row.student_id,
                    row.name,
                    row.total_score,
                    row.objective_score,
                    row.subjective_score,
                    row.status.value,
                ]
            )
        buffer = BytesIO()
        workbook.save(buffer)
        return f"exam-{exam_id}-scores.xlsx", buffer.getvalue()
