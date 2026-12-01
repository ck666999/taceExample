"""题目接入层：只做参数接收、依赖装配与 DTO 返回。"""

from uuid import uuid4

from app.core.deps import Principal, require_permissions
from app.core.errors import AppError, ErrorCode
from app.core.schemas import ApiResponse, Page, TaskRef
from app.infrastructure.db.session import get_session
from app.modules.platform import file_service, task_service
from app.modules.question.generator import start_generate
from app.modules.question.importer import run_import
from app.modules.question.repository import SqlAlchemyQuestionRepository
from app.modules.question.review_tasks import start_analysis, start_review
from app.modules.question.schemas import (
    AnswerAnalysis,
    CheckAnswerRequest,
    CheckAnswerResult,
    QuestionCreate,
    QuestionGenerateRequest,
    QuestionOut,
    QuestionStats,
    ReviewDecisionRequest,
)
from app.modules.question.service import QuestionService
from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> QuestionService:
    return QuestionService(SqlAlchemyQuestionRepository(session))


@router.get("", response_model=ApiResponse[Page[QuestionOut]], summary="分页查询题目")
async def list_questions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    subject: str | None = None,
    grade: str | None = None,
    type_: str | None = Query(default=None, alias="type"),
    keyword: str | None = None,
    quality_status: str | None = None,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[Page[QuestionOut]]:
    items, total = await service.search(
        principal.tenant_id,
        page=page,
        page_size=page_size,
        subject=subject,
        grade=grade,
        type_=type_,
        keyword=keyword,
        quality_status=quality_status,
    )
    return ApiResponse(data=Page(list=items, page=page, page_size=page_size, total=total))


@router.post(
    "",
    response_model=ApiResponse[QuestionOut],
    status_code=status.HTTP_201_CREATED,
    summary="新建题目",
)
async def create_question(
    payload: QuestionCreate,
    principal: Principal = Depends(require_permissions("question:write")),
    service: QuestionService = Depends(get_service),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ApiResponse[QuestionOut]:
    question = await service.create(
        principal.tenant_id,
        payload,
        principal.user_id,
        idempotency_key=idempotency_key,
    )
    return ApiResponse(data=question)


@router.post(
    "/import",
    response_model=ApiResponse[TaskRef],
    status_code=status.HTTP_202_ACCEPTED,
    summary="批量导入（Excel）",
)
async def import_questions(
    file: UploadFile = File(...),
    mode: str = Form(default="EXCEL"),
    principal: Principal = Depends(require_permissions("question:write")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TaskRef]:
    if mode.upper() != "EXCEL":
        raise AppError(ErrorCode.BAD_REQUEST, "一期仅支持 EXCEL 模式导入")
    content = await file.read()
    if not content:
        raise AppError(ErrorCode.BAD_REQUEST, "文件内容为空")

    record = await file_service.save_upload(
        session,
        tenant_id=principal.tenant_id,
        uploaded_by=principal.user_id,
        filename=file.filename or "questions.xlsx",
        content_type=file.content_type,
        data=content,
        biz_type="IMPORT",
    )
    task = await task_service.create_task(
        session,
        tenant_id=principal.tenant_id,
        biz_type="QUESTION_IMPORT",
        biz_key=f"import-{uuid4().hex}",
        payload={"file_id": record.id, "mode": "EXCEL"},
        created_by=principal.user_id,
    )
    await run_import(
        session,
        task,
        content,
        tenant_id=principal.tenant_id,
        created_by=principal.user_id,
        repo=SqlAlchemyQuestionRepository(session),
    )
    return ApiResponse(data=TaskRef(task_id=task.id, status=task.status))


@router.get("/random", response_model=ApiResponse[QuestionOut], summary="随机抽题（同会话去重）")
async def random_question(
    subject: str,
    grade: str,
    type_: str = Query(alias="type"),
    kp_ids: list[int] = Query(default_factory=list),
    exclude_ids: list[int] = Query(default_factory=list),
    min_difficulty: float | None = Query(default=None, ge=0, le=1),
    max_difficulty: float | None = Query(default=None, ge=0, le=1),
    session_id: str | None = Query(default=None, min_length=1, max_length=128),
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    question = await service.random(
        principal.tenant_id,
        subject=subject,
        grade=grade,
        type_=type_,
        kp_ids=kp_ids,
        exclude_ids=exclude_ids,
        min_difficulty=min_difficulty,
        max_difficulty=max_difficulty,
        user_id=principal.user_id,
        session_id=session_id,
    )
    return ApiResponse(data=question)


@router.get("/export", summary="导出题目")
async def export_questions(
    format_: str = Query(alias="format"),
    ids: list[int] = Query(default_factory=list),
    subject: str | None = None,
    grade: str | None = None,
    type_: str | None = Query(default=None, alias="type"),
    keyword: str | None = None,
    quality_status: str | None = None,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> StreamingResponse:
    filename, content = await service.export(
        principal.tenant_id,
        fmt=format_,
        ids=ids or None,
        subject=subject,
        grade=grade,
        type_=type_,
        keyword=keyword,
        quality_status=quality_status,
    )
    return StreamingResponse(
        iter([content]),
        media_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            if format_.lower() == "docx"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/stats",
    response_model=ApiResponse[QuestionStats],
    summary="题目统计",
)
async def question_stats(
    subject: str | None = None,
    grade: str | None = None,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionStats]:
    data = await service.stats(principal.tenant_id, subject=subject, grade=grade)
    return ApiResponse(data=data)


@router.get("/{question_id}", response_model=ApiResponse[QuestionOut], summary="题目详情")
async def get_question(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    return ApiResponse(data=await service.get(principal.tenant_id, question_id))


@router.put("/{question_id}", response_model=ApiResponse[QuestionOut], summary="编辑题目")
async def update_question(
    question_id: int,
    payload: QuestionCreate,
    principal: Principal = Depends(require_permissions("question:write")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    # 一期：编辑走「作废 + 新建」保持历史可复现，避免原地修改污染快照
    question = await service.update(principal.tenant_id, question_id, payload, principal.user_id)
    return ApiResponse(data=question)


@router.delete("/{question_id}", response_model=ApiResponse[None], summary="逻辑删除")
async def delete_question(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:write")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[None]:
    await service.delete(principal.tenant_id, question_id)
    return ApiResponse(data=None)


@router.post(
    "/{question_id}/check-answer",
    response_model=ApiResponse[CheckAnswerResult],
    summary="答案核对（客观题）",
)
async def check_answer(
    question_id: int,
    payload: CheckAnswerRequest,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[CheckAnswerResult]:
    result = await service.check_answer(principal.tenant_id, question_id, payload)
    return ApiResponse(data=result)


@router.post(
    "/{question_id}/review",
    response_model=ApiResponse[TaskRef],
    status_code=status.HTTP_202_ACCEPTED,
    summary="AI 审题（异步任务）",
)
async def ai_review_question(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:review")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TaskRef]:
    task = await start_review(
        session,
        tenant_id=principal.tenant_id,
        question_id=question_id,
        created_by=principal.user_id,
        repo=SqlAlchemyQuestionRepository(session),
    )
    return ApiResponse(data=task)


@router.post(
    "/{question_id}/analysis",
    response_model=ApiResponse[TaskRef],
    status_code=status.HTTP_202_ACCEPTED,
    summary="生成解析（异步任务）",
)
async def generate_question_analysis(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:write")),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[TaskRef]:
    task = await start_analysis(
        session,
        tenant_id=principal.tenant_id,
        question_id=question_id,
        created_by=principal.user_id,
        repo=SqlAlchemyQuestionRepository(session),
    )
    return ApiResponse(data=task)


@router.post(
    "/{question_id}/answer-analysis",
    response_model=ApiResponse[AnswerAnalysis],
    summary="AI 阅题（作答分析）",
)
async def analyze_question_answer(
    question_id: int,
    payload: CheckAnswerRequest,
    principal: Principal = Depends(require_permissions("question:read")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[AnswerAnalysis]:
    return ApiResponse(
        data=await service.answer_analysis(principal.tenant_id, question_id, payload)
    )


@router.post(
    "/{question_id}/review-decision",
    response_model=ApiResponse[QuestionOut],
    summary="教师审核题目（通过/驳回）",
)
async def review_decision(
    question_id: int,
    payload: ReviewDecisionRequest,
    principal: Principal = Depends(require_permissions("question:review")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    question = await service.review_decision(
        principal.tenant_id, question_id, payload, principal.user_id
    )
    return ApiResponse(data=question)


@router.post(
    "/{question_id}/publish",
    response_model=ApiResponse[QuestionOut],
    summary="发布题目",
)
async def publish_question(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:publish")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    return ApiResponse(
        data=await service.publish(principal.tenant_id, question_id, operator_id=principal.user_id)
    )


@router.post(
    "/{question_id}/archive",
    response_model=ApiResponse[QuestionOut],
    summary="作废题目",
)
async def archive_question(
    question_id: int,
    principal: Principal = Depends(require_permissions("question:write")),
    service: QuestionService = Depends(get_service),
) -> ApiResponse[QuestionOut]:
    return ApiResponse(
        data=await service.archive(principal.tenant_id, question_id, operator_id=principal.user_id)
    )


@router.post(
    "/generate",
    response_model=ApiResponse[TaskRef],
    status_code=status.HTTP_202_ACCEPTED,
    summary="AI 出题（异步任务）",
)
async def generate_questions(
    payload: QuestionGenerateRequest,
    principal: Principal = Depends(require_permissions("question:generate")),
    session: AsyncSession = Depends(get_session),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ApiResponse[TaskRef]:
    task = await start_generate(
        session,
        tenant_id=principal.tenant_id,
        created_by=principal.user_id,
        payload=payload,
        idempotency_key=idempotency_key,
        repo=SqlAlchemyQuestionRepository(session),
    )
    return ApiResponse(data=task)
