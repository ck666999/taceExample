"""试卷与考试接入层：只做参数接收、依赖装配与 DTO 返回。"""

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.exam.repository import SqlAlchemyExamRepository
from app.modules.exam.schemas import (
    ExamCreate,
    ExamOut,
    ExamPaperOut,
    ExamUpdate,
    MyExamOut,
    PaperAssembleRequest,
    PaperAssembleResult,
    PaperCreate,
    PaperOut,
    PaperQuestionsRequest,
    PaperValidation,
    ParticipantList,
    ParticipantUpdate,
    SubmitRequest,
    SubmitResult,
)
from app.modules.exam.service import ExamService
from app.modules.question.repository import SqlAlchemyQuestionRepository
from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> ExamService:
    return ExamService(
        SqlAlchemyExamRepository(session),
        SqlAlchemyQuestionRepository(session),
    )


# ---- 试卷 ----


@router.get("/papers", response_model=ApiResponse[Page[PaperOut]], summary="分页查询试卷")
async def list_papers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_: str | None = Query(default=None, alias="status"),
    keyword: str | None = None,
    principal: Principal = Depends(require_permissions("paper:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[Page[PaperOut]]:
    items, total = await service.list_papers(
        principal.tenant_id,
        page=page,
        page_size=page_size,
        status=status_,
        keyword=keyword,
    )
    return ApiResponse(data=Page(list=items, page=page, page_size=page_size, total=total))


@router.post(
    "/papers",
    response_model=ApiResponse[PaperOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建试卷",
)
async def create_paper(
    payload: PaperCreate,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.create_paper(principal.tenant_id, payload, principal.user_id)
    return ApiResponse(data=paper)


@router.get("/papers/{paper_id}", response_model=ApiResponse[PaperOut], summary="试卷详情")
async def get_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    return ApiResponse(data=await service.get_paper(principal.tenant_id, paper_id))


@router.put("/papers/{paper_id}", response_model=ApiResponse[PaperOut], summary="更新试卷基本信息")
async def update_paper(
    paper_id: int,
    payload: PaperCreate,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.update_paper(principal.tenant_id, paper_id, payload)
    return ApiResponse(data=paper)


@router.put(
    "/papers/{paper_id}/questions",
    response_model=ApiResponse[PaperOut],
    summary="设置题目、分值与顺序（整体替换）",
)
async def replace_paper_questions(
    paper_id: int,
    payload: PaperQuestionsRequest,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.replace_questions(principal.tenant_id, paper_id, payload)
    return ApiResponse(data=paper)


@router.post(
    "/papers/{paper_id}/validate",
    response_model=ApiResponse[PaperValidation],
    summary="试卷结构校验",
)
async def validate_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperValidation]:
    result = await service.validate_paper(principal.tenant_id, paper_id)
    return ApiResponse(data=result)


@router.post(
    "/papers/{paper_id}/publish",
    response_model=ApiResponse[PaperOut],
    summary="发布试卷",
)
async def publish_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:publish")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.publish_paper(principal.tenant_id, paper_id)
    return ApiResponse(data=paper)


@router.post(
    "/papers/{paper_id}/assemble",
    response_model=ApiResponse[PaperAssembleResult],
    summary="规则组卷（按配比自动选题，可预览）",
)
async def assemble_paper(
    paper_id: int,
    payload: PaperAssembleRequest,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperAssembleResult]:
    result = await service.assemble(principal.tenant_id, paper_id, payload)
    return ApiResponse(data=result)


@router.post(
    "/papers/{paper_id}/duplicate",
    response_model=ApiResponse[PaperOut],
    status_code=status.HTTP_201_CREATED,
    summary="复制试卷",
)
async def duplicate_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.duplicate_paper(principal.tenant_id, paper_id, principal.user_id)
    return ApiResponse(data=paper)


@router.post(
    "/papers/{paper_id}/archive",
    response_model=ApiResponse[PaperOut],
    summary="作废试卷",
)
async def archive_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[PaperOut]:
    paper = await service.archive_paper(principal.tenant_id, paper_id)
    return ApiResponse(data=paper)


@router.delete(
    "/papers/{paper_id}",
    response_model=ApiResponse[None],
    summary="删除草稿试卷",
)
async def delete_paper(
    paper_id: int,
    principal: Principal = Depends(require_permissions("paper:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[None]:
    await service.delete_paper(principal.tenant_id, paper_id)
    return ApiResponse(data=None)


@router.get("/papers/{paper_id}/export", summary="导出试卷（Word，不含答案）")
async def export_paper(
    paper_id: int,
    format_: str = Query(alias="format"),
    principal: Principal = Depends(require_permissions("paper:read")),
    service: ExamService = Depends(get_service),
) -> StreamingResponse:
    filename, content = await service.export_paper(principal.tenant_id, paper_id, format_)
    return StreamingResponse(
        iter([content]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---- 考试 ----


@router.get("/exams", response_model=ApiResponse[Page[ExamOut]], summary="分页查询考试")
async def list_exams(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_: str | None = Query(default=None, alias="status"),
    keyword: str | None = None,
    principal: Principal = Depends(require_permissions("exam:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[Page[ExamOut]]:
    items, total = await service.list_exams(
        principal.tenant_id,
        page=page,
        page_size=page_size,
        status=status_,
        keyword=keyword,
    )
    return ApiResponse(data=Page(list=items, page=page, page_size=page_size, total=total))


@router.post(
    "/exams",
    response_model=ApiResponse[ExamOut],
    status_code=status.HTTP_201_CREATED,
    summary="创建考试",
)
async def create_exam(
    payload: ExamCreate,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamOut]:
    exam = await service.create_exam(principal.tenant_id, payload, principal.user_id)
    return ApiResponse(data=exam)


@router.get(
    "/exams/my",
    response_model=ApiResponse[Page[MyExamOut]],
    summary="我的考试（学生视角）",
)
async def list_my_exams(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("exam:take")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[Page[MyExamOut]]:
    items, total = await service.list_my_exams(
        principal.tenant_id, principal.user_id, page=page, page_size=page_size
    )
    return ApiResponse(data=Page(list=items, page=page, page_size=page_size, total=total))


@router.get("/exams/{exam_id}", response_model=ApiResponse[ExamOut], summary="考试详情")
async def get_exam(
    exam_id: int,
    principal: Principal = Depends(require_permissions("exam:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamOut]:
    return ApiResponse(data=await service.get_exam(principal.tenant_id, exam_id))


@router.put("/exams/{exam_id}", response_model=ApiResponse[ExamOut], summary="修改考试")
async def update_exam(
    exam_id: int,
    payload: ExamUpdate,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamOut]:
    exam = await service.update_exam(principal.tenant_id, exam_id, payload)
    return ApiResponse(data=exam)


@router.post("/exams/{exam_id}/start", response_model=ApiResponse[ExamOut], summary="开始考试")
async def start_exam(
    exam_id: int,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamOut]:
    exam = await service.start_exam(principal.tenant_id, exam_id)
    return ApiResponse(data=exam)


@router.post("/exams/{exam_id}/finish", response_model=ApiResponse[ExamOut], summary="结束考试")
async def finish_exam(
    exam_id: int,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamOut]:
    exam = await service.finish_exam(principal.tenant_id, exam_id)
    return ApiResponse(data=exam)


@router.delete(
    "/exams/{exam_id}",
    response_model=ApiResponse[None],
    summary="删除待开始考试",
)
async def delete_exam(
    exam_id: int,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[None]:
    await service.delete_exam(principal.tenant_id, exam_id)
    return ApiResponse(data=None)


@router.get(
    "/exams/{exam_id}/paper",
    response_model=ApiResponse[ExamPaperOut],
    summary="学生取卷（不含答案）",
)
async def get_exam_paper(
    exam_id: int,
    principal: Principal = Depends(require_permissions("exam:take", "exam:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ExamPaperOut]:
    paper = await service.get_paper_for_student(principal.tenant_id, exam_id, principal.user_id)
    return ApiResponse(data=paper)


@router.post(
    "/exams/{exam_id}/submit",
    response_model=ApiResponse[SubmitResult],
    summary="提交答卷（幂等）",
)
async def submit_exam(
    exam_id: int,
    payload: SubmitRequest,
    principal: Principal = Depends(require_permissions("exam:take")),
    service: ExamService = Depends(get_service),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ApiResponse[SubmitResult]:
    result = await service.submit(
        principal.tenant_id,
        exam_id,
        principal.user_id,
        payload,
        idempotency_key=idempotency_key,
    )
    return ApiResponse(data=result)


@router.get(
    "/exams/{exam_id}/participants",
    response_model=ApiResponse[ParticipantList],
    summary="应考名单",
)
async def list_participants(
    exam_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permissions("exam:read")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ParticipantList]:
    result = await service.list_participants(
        principal.tenant_id, exam_id, page=page, page_size=page_size
    )
    return ApiResponse(data=result)


@router.put(
    "/exams/{exam_id}/participants",
    response_model=ApiResponse[ParticipantList],
    summary="设置应考名单（整体替换）",
)
async def replace_participants(
    exam_id: int,
    payload: ParticipantUpdate,
    principal: Principal = Depends(require_permissions("exam:write")),
    service: ExamService = Depends(get_service),
) -> ApiResponse[ParticipantList]:
    result = await service.replace_participants(
        principal.tenant_id, exam_id, payload, operator_id=principal.user_id
    )
    return ApiResponse(data=result)
