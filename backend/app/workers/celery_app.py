"""Celery 入口：一期只有队列与重试策略，任务按批次补充。

Worker 内不要复用 FastAPI 的事件循环：任务函数用 asyncio.run() 包裹独立会话。
"""

from app.core.config import settings
from celery import Celery

celery_app = Celery("ejqw", broker=settings.mq_url, backend=settings.redis_url)

celery_app.conf.update(
    task_default_queue="default",
    task_queues={
        "default": {"exchange": "default", "routing_key": "default"},
        "ai": {"exchange": "ai", "routing_key": "ai"},
        "grading": {"exchange": "grading", "routing_key": "grading"},
    },
    task_routes={
        "app.workers.tasks.generate.*": {"queue": "ai"},
        "app.workers.tasks.grade.*": {"queue": "grading"},
    },
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_send_sent_event=True,
    worker_send_task_events=True,
    task_time_limit=600,
    task_soft_time_limit=540,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    timezone="Asia/Shanghai",
)
