"""阅卷接入层：只做参数接收、依赖装配与 DTO 返回。"""

from app.core.deps import Principal, require_permissions
from app.core.schemas import ApiResponse, Page
from app.infrastructure.db.session import get_session
from app.modules.grading.repository import SqlAlchemyGradingRepository
from app.modules.grading.schemas import (
    GradingTaskOut,
    MyScore,
    Report,
    ReviewItem,
    ReviewQueue,
    ScoreRelease,
    ScoreRow,
    ScoreUpdateRequest,
)
from app.modules.grading.service import GradingService
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


def get_service(session: AsyncSession = Depends(get_session)) -> GradingService:
    return GradingService(SqlAlchemyGradingRepository(session), session)


@router.post(
    "/exams/{exam_id}/grade",
    response_model=ApiResponse[GradingTaskOut],
    status_code=status.HTTP_202_ACCEPTED,
    summary="触发阅卷",
)
async def start_grading(
    exam_id: int,
    principal: Principal = Depends(require_permissions("grading:run")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[GradingTaskOut]:
    task = await service.start_grading(principal.tenant_id, exam_id, principal.user_id)
    return ApiResponse(data=task)


@router.get(
    "/exams/{exam_id}/grade/tasks",
    response_model=ApiResponse[GradingTaskOut],
    summary="阅卷进度",
)
async def get_grading_progress(
    exam_id: int,
    principal: Principal = Depends(require_permissions("grading:read")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[GradingTaskOut]:
    return ApiResponse(data=await service.get_progress(principal.tenant_id, exam_id))


@router.get(
    "/exams/{exam_id}/review-queue",
    response_model=ApiResponse[ReviewQueue],
    summary="低置信复核队列",
)
async def get_review_queue(
    exam_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    question_id: int | None = Query(default=None, ge=1),
    student_id: int | None = Query(default=None, ge=1),
    max_confidence: float | None = Query(default=None, ge=0, le=1),
    principal: Principal = Depends(require_permissions("grading:review")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[ReviewQueue]:
    queue = await service.review_queue(
        principal.tenant_id,
        exam_id,
        page=page,
        page_size=page_size,
        question_id=question_id,
        student_id=student_id,
        max_confidence=max_confidence,
    )
    return ApiResponse(data=queue)


@router.put(
    "/exams/{exam_id}/answers/{answer_id}/score",
    response_model=ApiResponse[ReviewItem],
    summary="教师改分",
)
async def update_answer_score(
    exam_id: int,
    answer_id: int,
    payload: ScoreUpdateRequest,
    principal: Principal = Depends(require_permissions("grading:review")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[ReviewItem]:
    item = await service.update_score(
        principal.tenant_id, exam_id, answer_id, payload, principal.user_id
    )
    return ApiResponse(data=item)


@router.get(
    "/exams/{exam_id}/report",
    response_model=ApiResponse[Report],
    summary="评考报告",
)
async def get_report(
    exam_id: int,
    principal: Principal = Depends(require_permissions("report:read")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[Report]:
    return ApiResponse(data=await service.report(principal.tenant_id, exam_id))


@router.post(
    "/exams/{exam_id}/publish-scores",
    response_model=ApiResponse[ScoreRelease],
    summary="发布成绩",
)
async def publish_scores(
    exam_id: int,
    principal: Principal = Depends(require_permissions("score:publish")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[ScoreRelease]:
    return ApiResponse(data=await service.publish_scores(principal.tenant_id, exam_id))


@router.post(
    "/exams/{exam_id}/withdraw-scores",
    response_model=ApiResponse[ScoreRelease],
    summary="撤回成绩",
)
async def withdraw_scores(
    exam_id: int,
    principal: Principal = Depends(require_permissions("score:publish")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[ScoreRelease]:
    return ApiResponse(data=await service.withdraw_scores(principal.tenant_id, exam_id))


@router.get(
    "/exams/{exam_id}/my-score",
    response_model=ApiResponse[MyScore],
    summary="我的成绩单（学生视角）",
)
async def get_my_score(
    exam_id: int,
    principal: Principal = Depends(require_permissions("score:self")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[MyScore]:
    return ApiResponse(data=await service.my_score(principal.tenant_id, exam_id, principal.user_id))


@router.get(
    "/exams/{exam_id}/scores",
    response_model=ApiResponse[Page[ScoreRow]],
    summary="成绩列表",
)
async def list_scores(
    exam_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_: str | None = Query(default=None, alias="status"),
    keyword: str | None = None,
    principal: Principal = Depends(require_permissions("report:read")),
    service: GradingService = Depends(get_service),
) -> ApiResponse[Page[ScoreRow]]:
    data = await service.list_scores(
        principal.tenant_id,
        exam_id,
        page=page,
        page_size=page_size,
        status_filter=status_,
        keyword=keyword,
    )
    return ApiResponse(data=data)


@router.get(
    "/exams/{exam_id}/export",
    summary="导出成绩",
    responses={
        200: {
            "content": {"application/octet-stream": {}},
            "description": "Excel 文件流",
        }
    },
)
async def export_scores(
    exam_id: int,
    format_: str = Query(alias="format"),
    principal: Principal = Depends(require_permissions("report:export")),
    service: GradingService = Depends(get_service),
) -> StreamingResponse:
    filename, content = await service.export_scores(principal.tenant_id, exam_id, format_)
    return StreamingResponse(
        iter([content]),
        media_type=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
