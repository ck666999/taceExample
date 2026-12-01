"""Excel 题目导入：解析、逐行校验、批量入库与报告。

模板约定（一期）：
- 表头使用 QuestionCreate 字段名：
  stem/answer/analysis/grade/subject/type/difficulty/options/kp_ids。
- options 形如 ``A:内容|B:内容*``，尾部 ``*`` 标记正确项。
- kp_ids 用逗号、顿号或空格分隔。
"""

from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.modules.platform.models import AiTask
from app.modules.question.repository import QuestionRepository
from app.modules.question.schemas import (
    ImportReport,
    ImportRowError,
    OptionIn,
    QuestionCreate,
    QuestionSource,
    QuestionType,
)
from app.modules.question.service import QuestionService
from app.shared.idempotency import IdempotencyGuard
from openpyxl import load_workbook
from pydantic import ValidationError

HEADERS = (
    "stem",
    "answer",
    "analysis",
    "grade",
    "subject",
    "type",
    "difficulty",
    "options",
    "kp_ids",
)
REQUIRED_HEADERS = ("stem", "answer", "grade", "subject", "type")
_OPTION_SPLIT = "|"
_KP_SPLIT = r"[,，、\s]+"


def _text(values: dict[str, Any], name: str) -> str:
    value = values.get(name)
    return "" if value is None else str(value).strip()


def parse_excel(content: bytes) -> list[tuple[int, dict[str, Any]]]:
    """返回 [(Excel 行号, 行数据)]，行号从 2 开始（1 为表头）。"""
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    header = next(rows, None)
    if not header:
        raise AppError(ErrorCode.BAD_REQUEST, "Excel 内容为空")
    mapping = {
        str(name).strip().lower(): index
        for index, name in enumerate(header)
        if name is not None and str(name).strip()
    }
    missing = [name for name in REQUIRED_HEADERS if name not in mapping]
    if missing:
        raise AppError(ErrorCode.BAD_REQUEST, f"Excel 缺少表头：{','.join(missing)}")

    parsed: list[tuple[int, dict[str, Any]]] = []
    for row_no, raw in enumerate(rows, start=2):
        if raw is None or all(value in (None, "") for value in raw):
            continue
        values = {
            name: raw[mapping[name]] if name in mapping and mapping[name] < len(raw) else None
            for name in HEADERS
        }
        parsed.append((row_no, values))
    return parsed


def _parse_options(row_no: int, raw: str) -> tuple[list[OptionIn], list[ImportRowError]]:
    errors: list[ImportRowError] = []
    options: list[OptionIn] = []
    for segment in raw.split(_OPTION_SPLIT) if raw else []:
        segment = segment.strip()
        if not segment:
            continue
        key, sep, content = segment.partition(":")
        if not sep or not key.strip() or not content.strip():
            errors.append(
                ImportRowError(
                    row=row_no,
                    field="options",
                    code="INVALID_OPTIONS",
                    message=f"选项格式应为 A:内容，实际为 {segment}",
                )
            )
            continue
        correct = content.strip().endswith("*")
        options.append(
            OptionIn(
                key=key.strip(),
                content=content.strip().rstrip("*").strip(),
                is_correct=correct,
            )
        )
    return options, errors


def build_payload(
    row_no: int, values: dict[str, Any]
) -> tuple[QuestionCreate | None, list[ImportRowError]]:
    errors: list[ImportRowError] = []

    def error(field: str, code: str, message: str) -> None:
        errors.append(ImportRowError(row=row_no, field=field, code=code, message=message))

    for field in REQUIRED_HEADERS:
        if not _text(values, field):
            error(field, "MISSING_FIELD", "必填字段为空")

    type_raw = _text(values, "type").upper()
    question_type: QuestionType | None = None
    if type_raw:
        try:
            question_type = QuestionType(type_raw)
        except ValueError:
            error("type", "INVALID_TYPE", f"不支持的题型：{type_raw}")

    difficulty_raw = _text(values, "difficulty")
    difficulty = 0.5
    if difficulty_raw:
        try:
            difficulty = float(difficulty_raw)
        except ValueError:
            error("difficulty", "INVALID_DIFFICULTY", "难度必须是 0–1 之间的数字")
        else:
            if not 0 <= difficulty <= 1:
                error("difficulty", "INVALID_DIFFICULTY", "难度必须是 0–1 之间的数字")

    options, option_errors = _parse_options(row_no, _text(values, "options"))
    errors.extend(option_errors)

    kp_ids: list[int] = []
    kp_raw = _text(values, "kp_ids")
    if kp_raw:
        for part in re.split(_KP_SPLIT, kp_raw):
            if not part:
                continue
            try:
                kp_ids.append(int(part))
            except ValueError:
                error("kp_ids", "INVALID_KP", f"知识点 ID 必须是整数：{part}")
                break

    if errors:
        return None, errors

    try:
        payload = QuestionCreate(
            stem=_text(values, "stem"),
            answer=_text(values, "answer"),
            analysis=_text(values, "analysis") or None,
            grade=_text(values, "grade"),
            subject=_text(values, "subject").upper(),
            type=question_type,
            difficulty=difficulty,
            options=options,
            kp_ids=kp_ids,
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        field = str(first.get("loc", ("",))[0])
        return None, [
            ImportRowError(
                row=row_no,
                field=field,
                code="INVALID_PAYLOAD",
                message=str(first.get("msg", "字段校验失败")),
            )
        ]
    return payload, []


async def run_import(
    session: Any,
    task: AiTask,
    content: bytes,
    *,
    tenant_id: int,
    created_by: int | None,
    repo: QuestionRepository,
    guard: IdempotencyGuard | None = None,
) -> ImportReport | None:
    """执行导入并把结果回写任务；解析级失败时任务置 FAILED。"""
    task.status = "RUNNING"
    task.started_at = datetime.now()
    await session.commit()

    try:
        rows = parse_excel(content)
    except AppError as exc:
        task.status = "FAILED"
        task.error_msg = exc.message[:512]
        task.finished_at = datetime.now()
        await session.commit()
        return None

    report = ImportReport(total=len(rows))
    service = QuestionService(repo, guard)
    for row_no, values in rows:
        payload, row_errors = build_payload(row_no, values)
        if row_errors:
            report.errors.extend(row_errors)
            report.failed += 1
            continue
        try:
            await service.create(tenant_id, payload, created_by or 0, source=QuestionSource.IMPORT)
            report.success += 1
        except AppError as exc:
            code = "DUPLICATE" if exc.code == ErrorCode.CONFLICT else "INVALID"
            report.errors.append(ImportRowError(row=row_no, code=code, message=exc.message))
            report.failed += 1
        except Exception as exc:  # noqa: BLE001 - 单行失败不得中断整批
            report.errors.append(
                ImportRowError(row=row_no, code="INTERNAL", message=str(exc)[:200])
            )
            report.failed += 1

    task.status = "SUCCESS"
    task.result_json = report.model_dump()
    task.finished_at = datetime.now()
    await session.commit()
    return report
