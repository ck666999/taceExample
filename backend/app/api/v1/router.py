"""V1 路由聚合：只 include，不写路由实现。"""

from app.modules.exam.report_router import router as report_router
from app.modules.exam.router import router as exam_router
from app.modules.grading.router import router as grading_router
from app.modules.identity.admin_router import router as admin_user_router
from app.modules.identity.router import router as identity_router
from app.modules.notice.router import router as notice_router
from app.modules.platform.admin_router import router as admin_router
from app.modules.platform.admin_tenant_router import router as admin_tenant_router
from app.modules.platform.file_router import router as file_router
from app.modules.platform.router import router as platform_router
from app.modules.question.knowledge_router import router as knowledge_router
from app.modules.question.router import router as question_router
from app.modules.tutor.router import router as tutor_router
from fastapi import APIRouter

api_router = APIRouter()
api_router.include_router(identity_router)
api_router.include_router(question_router, prefix="/questions", tags=["题目"])
api_router.include_router(knowledge_router, prefix="/knowledge-points", tags=["题目"])
api_router.include_router(exam_router, tags=["考试"])
api_router.include_router(report_router, tags=["成绩"])
api_router.include_router(grading_router, tags=["考试"])
api_router.include_router(tutor_router, prefix="/xoe", tags=["小E"])
api_router.include_router(platform_router)
api_router.include_router(file_router)
api_router.include_router(admin_router)
api_router.include_router(admin_tenant_router)
api_router.include_router(admin_user_router)
api_router.include_router(notice_router)


@api_router.get("/ping", tags=["platform"], summary="连通性检查")
async def ping() -> dict:
    return {"pong": True}
