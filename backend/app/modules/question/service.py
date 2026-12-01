"""题目应用服务：用例编排与事务边界，不含 SQL、不含 HTTP 语义。"""

import hashlib
import re
from io import BytesIO

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.modules.question.repository import QuestionRepository
from app.modules.question.schemas import (
    AnswerAnalysis,
    CheckAnswerRequest,
    CheckAnswerResult,
    PublishStatus,
    QualityStatus,
    QuestionCreate,
    QuestionOut,
    QuestionSource,
    QuestionStats,
    QuestionType,
    ReviewDecision,
    ReviewDecisionRequest,
)
from app.shared.idempotency import IdempotencyGuard, fingerprint, get_idempotency_guard
from docx import Document
from docx.shared import Cm
from openpyxl import Workbook
from redis.asyncio import Redis
from redis.exceptions import RedisError

_CREATE_SCOPE = "questions:create"
_MULTI_ANSWER_SPLIT = re.compile(r"[,，\s]+")


class QuestionService:
    def __init__(self, repo: QuestionRepository, guard: IdempotencyGuard | None = None) -> None:
        self._repo = repo
        self._guard = guard

    async def get(self, tenant_id: int, question_id: int) -> QuestionOut:
        question = await self._repo.get(tenant_id, question_id)
        if question is None:
            raise AppError(ErrorCode.NOT_FOUND, "题目不存在")
        return question

    async def search(
        self,
        tenant_id: int,
        *,
        page: int,
        page_size: int,
        subject: str | None = None,
        grade: str | None = None,
        type_: str | None = None,
        keyword: str | None = None,
        quality_status: str | None = None,
        ids: list[int] | None = None,
    ) -> tuple[list[QuestionOut], int]:
        return await self._repo.search(
            tenant_id,
            page=page,
            page_size=page_size,
            subject=subject,
            grade=grade,
            type_=type_,
            keyword=keyword,
            quality_status=quality_status,
            ids=ids,
        )

    @staticmethod
    def _validate(payload: QuestionCreate) -> None:
        """入库前强校验：知识点必填（AC-T-10），选择题选项与答案一致。"""
        if not payload.kp_ids:
            raise AppError(ErrorCode.BAD_REQUEST, "题目必须携带知识点标签")
        if payload.type not in {QuestionType.SINGLE, QuestionType.MULTI}:
            return
        if not payload.options:
            raise AppError(ErrorCode.BAD_REQUEST, "选择题必须提供选项")

        keys = [option.key.strip().upper() for option in payload.options]
        if len(set(keys)) != len(keys):
            raise AppError(ErrorCode.BAD_REQUEST, "选项 key 不能重复")
        correct = [
            key for key, option in zip(keys, payload.options, strict=True) if option.is_correct
        ]

        if payload.type == QuestionType.SINGLE:
            if len(correct) > 1:
                raise AppError(ErrorCode.BAD_REQUEST, "单选题只能有一个正确选项")
            if correct and payload.answer.strip().upper() != correct[0]:
                raise AppError(ErrorCode.BAD_REQUEST, "答案与正确选项不一致")
            return

        if correct:
            answer_keys = {
                part for part in _MULTI_ANSWER_SPLIT.split(payload.answer.strip().upper()) if part
            }
            if answer_keys != set(correct):
                raise AppError(ErrorCode.BAD_REQUEST, "答案与正确选项不一致")

    async def create(
        self,
        tenant_id: int,
        payload: QuestionCreate,
        created_by: int,
        *,
        source: QuestionSource = QuestionSource.MANUAL,
        idempotency_key: str | None = None,
        commit: bool = True,
    ) -> QuestionOut:
        self._validate(payload)
        body_fingerprint = fingerprint(payload.model_dump(mode="json"))
        guard = self._guard or get_idempotency_guard()

        if idempotency_key:
            replayed = await guard.reserve(
                _CREATE_SCOPE, tenant_id, idempotency_key, body_fingerprint
            )
            if replayed is not None:
                return QuestionOut.model_validate(replayed)

        try:
            if await self._repo.exists_stem(tenant_id, payload.stem.strip()):
                raise AppError(ErrorCode.CONFLICT, "已存在相同题干的题目")
            data = payload.model_dump(mode="json")
            data["created_by"] = created_by
            data["source"] = source.value
            question = await self._repo.create(tenant_id, data)
            if commit:
                await self._repo.commit()
        except Exception:
            if idempotency_key:
                await guard.release(_CREATE_SCOPE, tenant_id, idempotency_key)
            raise

        if idempotency_key:
            await guard.save(
                _CREATE_SCOPE,
                tenant_id,
                idempotency_key,
                body_fingerprint,
                question.model_dump(mode="json"),
            )
        return question

    async def update(
        self, tenant_id: int, question_id: int, payload: QuestionCreate, created_by: int
    ) -> QuestionOut:
        """编辑走「作废 + 新建」，避免已发布题目被原地修改污染试卷快照。"""
        await self.get(tenant_id, question_id)
        self._validate(payload)
        if await self._repo.exists_stem(tenant_id, payload.stem.strip(), exclude_id=question_id):
            raise AppError(ErrorCode.CONFLICT, "已存在相同题干的题目")

        data = payload.model_dump(mode="json")
        data["created_by"] = created_by
        data["source"] = QuestionSource.MANUAL.value

        await self._repo.update_lifecycle(tenant_id, question_id, PublishStatus.ARCHIVED.value)
        question = await self._repo.create(tenant_id, data)
        await self._repo.commit()
        return question

    async def _ensure_no_ongoing_reference(self, tenant_id: int, question_id: int) -> None:
        if await self._repo.has_ongoing_reference(tenant_id, question_id):
            raise AppError(ErrorCode.CONFLICT, "题目被进行中考试引用，不能删除或作废")

    async def delete(self, tenant_id: int, question_id: int) -> None:
        await self.get(tenant_id, question_id)
        await self._ensure_no_ongoing_reference(tenant_id, question_id)
        await self._repo.soft_delete(tenant_id, question_id)
        await self._repo.commit()

    async def review_decision(
        self,
        tenant_id: int,
        question_id: int,
        payload: ReviewDecisionRequest,
        operator_id: int | None = None,
    ) -> QuestionOut:
        question = await self.get(tenant_id, question_id)
        if payload.decision == ReviewDecision.REJECT and not (payload.reason or "").strip():
            raise AppError(ErrorCode.BAD_REQUEST, "驳回必须填写原因")
        if question.quality_status not in {QualityStatus.PENDING, QualityStatus.REVIEWING}:
            raise AppError(ErrorCode.CONFLICT, "当前质量状态不允许审核")

        target = (
            QualityStatus.PASS if payload.decision == ReviewDecision.PASS else QualityStatus.LOW
        )
        await self._repo.update_quality(tenant_id, question_id, target.value)
        await self._repo.add_audit(
            tenant_id,
            operator_id=operator_id,
            action=f"QUESTION_REVIEW_{payload.decision.value}",
            target_id=question_id,
            before={"quality_status": question.quality_status.value},
            after={"quality_status": target.value, "reason": payload.reason},
        )
        await self._repo.commit()
        return await self.get(tenant_id, question_id)

    async def publish(
        self, tenant_id: int, question_id: int, operator_id: int | None = None
    ) -> QuestionOut:
        question = await self.get(tenant_id, question_id)
        if question.quality_status != QualityStatus.PASS:
            raise AppError(ErrorCode.CONFLICT, "题目未通过审核，不能发布")
        if question.publish_status == PublishStatus.PUBLISHED:
            raise AppError(ErrorCode.CONFLICT, "题目已发布")
        if question.publish_status == PublishStatus.ARCHIVED:
            raise AppError(ErrorCode.CONFLICT, "已作废题目不能发布")

        await self._repo.update_lifecycle(tenant_id, question_id, PublishStatus.PUBLISHED.value)
        await self._repo.add_audit(
            tenant_id,
            operator_id=operator_id,
            action="QUESTION_PUBLISH",
            target_id=question_id,
            before={"publish_status": question.publish_status.value},
            after={"publish_status": PublishStatus.PUBLISHED.value},
        )
        await self._repo.commit()
        return await self.get(tenant_id, question_id)

    async def archive(
        self, tenant_id: int, question_id: int, operator_id: int | None = None
    ) -> QuestionOut:
        question = await self.get(tenant_id, question_id)
        if question.publish_status == PublishStatus.ARCHIVED:
            raise AppError(ErrorCode.CONFLICT, "题目已作废")
        await self._ensure_no_ongoing_reference(tenant_id, question_id)
        await self._repo.update_lifecycle(tenant_id, question_id, PublishStatus.ARCHIVED.value)
        await self._repo.add_audit(
            tenant_id,
            operator_id=operator_id,
            action="QUESTION_ARCHIVE",
            target_id=question_id,
            before={"publish_status": question.publish_status.value},
            after={"publish_status": PublishStatus.ARCHIVED.value},
        )
        await self._repo.commit()
        return await self.get(tenant_id, question_id)

    async def random(
        self,
        tenant_id: int,
        *,
        subject: str,
        grade: str,
        type_: str,
        kp_ids: list[int],
        exclude_ids: list[int],
        min_difficulty: float | None = None,
        max_difficulty: float | None = None,
        user_id: int,
        session_id: str | None = None,
    ) -> QuestionOut:
        if (
            min_difficulty is not None
            and max_difficulty is not None
            and min_difficulty > max_difficulty
        ):
            raise AppError(ErrorCode.BAD_REQUEST, "难度下限不能大于上限")

        excluded = set(exclude_ids)
        normalized_session = (session_id or "").strip()
        question: QuestionOut | None
        if not normalized_session:
            question = await self._repo.random_pick(
                tenant_id,
                subject=subject,
                grade=grade,
                type_=type_,
                kp_ids=kp_ids,
                exclude_ids=sorted(excluded),
                min_difficulty=min_difficulty,
                max_difficulty=max_difficulty,
            )
        else:
            session_hash = hashlib.sha256(normalized_session.encode("utf-8")).hexdigest()
            key = f"question:random:{tenant_id}:{user_id}:{session_hash}"
            client = Redis.from_url(settings.redis_url, decode_responses=True)
            try:
                async with client.lock(f"{key}:lock", timeout=5, blocking_timeout=3):
                    drawn = await client.smembers(key)
                    excluded.update(int(value) for value in drawn)
                    question = await self._repo.random_pick(
                        tenant_id,
                        subject=subject,
                        grade=grade,
                        type_=type_,
                        kp_ids=kp_ids,
                        exclude_ids=sorted(excluded),
                        min_difficulty=min_difficulty,
                        max_difficulty=max_difficulty,
                    )
                    if question is not None:
                        await client.sadd(key, question.id)
                        await client.expire(key, settings.cache_ttl_seconds)
            except RedisError as exc:
                raise AppError(ErrorCode.UPSTREAM, "抽题会话服务不可用") from exc
            finally:
                await client.aclose()

        if question is None:
            raise AppError(ErrorCode.NOT_FOUND, "当前条件下暂无可用题目")
        return question

    @staticmethod
    def _export_docx(
        items: list[QuestionOut], options: dict[int, list[tuple[str, str, int]]]
    ) -> bytes:
        document = Document()
        section = document.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.top_margin = section.bottom_margin = Cm(2)
        section.left_margin = section.right_margin = Cm(2)
        document.add_heading("题目导出", level=1)
        document.add_paragraph(f"共 {len(items)} 题")

        for index, item in enumerate(items, start=1):
            lines = [
                f"{index}. {item.stem}",
                *[f"　{key}. {content}" for key, content, _ in options.get(item.id, [])],
                f"答案：{item.answer}",
                f"解析：{item.analysis or '暂无'}",
                f"知识点 ID：{', '.join(str(kp_id) for kp_id in item.kp_ids)}",
                f"年级：{item.grade}　学科：{item.subject}　题型：{item.type.value}",
            ]
            for line_index, line in enumerate(lines):
                paragraph = document.add_paragraph(line)
                paragraph.paragraph_format.keep_together = True
                paragraph.paragraph_format.keep_with_next = line_index < len(lines) - 1

        buffer = BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    async def export(
        self,
        tenant_id: int,
        *,
        fmt: str,
        ids: list[int] | None = None,
        subject: str | None = None,
        grade: str | None = None,
        type_: str | None = None,
        keyword: str | None = None,
        quality_status: str | None = None,
    ) -> tuple[str, bytes]:
        format_ = (fmt or "").lower()
        if format_ not in {"xlsx", "docx"}:
            raise AppError(ErrorCode.BAD_REQUEST, "一期仅支持 xlsx/docx 导出")
        items, total = await self._repo.search(
            tenant_id,
            page=1,
            page_size=10000,
            subject=subject,
            grade=grade,
            type_=type_,
            keyword=keyword,
            quality_status=quality_status,
            ids=ids,
        )
        if total > 10000:
            raise AppError(ErrorCode.BAD_REQUEST, "导出数量超过 10000 条，请缩小筛选范围")
        options = await self._repo.options_for_export(tenant_id, [item.id for item in items])

        if format_ == "docx":
            return "questions.docx", self._export_docx(items, options)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "题目"
        sheet.append(
            [
                "id",
                "stem",
                "answer",
                "analysis",
                "grade",
                "subject",
                "type",
                "difficulty",
                "source",
                "quality_status",
                "publish_status",
                "options",
                "kp_ids",
                "created_at",
            ]
        )
        for item in items:
            option_text = "|".join(
                f"{key}:{content}{'*' if correct else ''}"
                for key, content, correct in options.get(item.id, [])
            )
            sheet.append(
                [
                    item.id,
                    item.stem,
                    item.answer,
                    item.analysis or "",
                    item.grade,
                    item.subject,
                    item.type.value,
                    item.difficulty,
                    item.source.value,
                    item.quality_status.value,
                    item.publish_status.value,
                    option_text,
                    ",".join(str(kp_id) for kp_id in item.kp_ids),
                    item.created_at,
                ]
            )
        buffer = BytesIO()
        workbook.save(buffer)
        return "questions.xlsx", buffer.getvalue()

    async def stats(
        self,
        tenant_id: int,
        *,
        subject: str | None = None,
        grade: str | None = None,
    ) -> QuestionStats:
        return QuestionStats(**(await self._repo.stats(tenant_id, subject=subject, grade=grade)))

    async def check_answer(
        self, tenant_id: int, question_id: int, payload: CheckAnswerRequest
    ) -> CheckAnswerResult:
        question = await self.get(tenant_id, question_id)
        # 客观题规则判分；主观题返回 None，交由阅卷流程
        if question.type.value in {"SINGLE", "MULTI", "JUDGE"}:
            correct = payload.answer.strip().upper() == question.answer.strip().upper()
        else:
            correct = None
        return CheckAnswerResult(
            question_id=question.id,
            correct=correct,
            expected=question.answer,
            explain=question.analysis,
        )

    async def answer_analysis(
        self, tenant_id: int, question_id: int, payload: CheckAnswerRequest
    ) -> AnswerAnalysis:
        question = await self.get(tenant_id, question_id)
        checked = await self.check_answer(tenant_id, question_id, payload)
        names = await self._repo.knowledge_names(tenant_id, question.kp_ids)
        knowledge = "、".join(names) or "本题相关知识点"
        better_solution = question.analysis or (
            f"重新梳理题干条件，按{knowledge}的规则逐步推导，"
            f"并与参考答案「{question.answer}」核对。"
        )

        if checked.correct is True:
            error_type = None
            next_steps = ["保持当前解法，尝试用另一种方法验证答案"]
        elif checked.correct is False:
            error_type = "作答与参考答案不一致，可能存在概念理解、条件转换或计算偏差"
            next_steps = [f"复习{knowledge}", "对照解析定位首个出错步骤，再完成一道同类题"]
        else:
            error_type = "主观题需结合评分标准或教师复核，当前不自动判定正误"
            next_steps = ["检查作答是否覆盖题目要求", "提交教师复核并根据反馈修订"]
        return AnswerAnalysis(
            question_id=question.id,
            correct=checked.correct,
            knowledge_points=names,
            error_type=error_type,
            better_solution=better_solution,
            next_steps=next_steps,
        )
