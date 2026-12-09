from celery import Celery

from app.core.config import settings
from app.workers.schedule import BEAT_SCHEDULE

celery_app = Celery(
    "freelance_job_aggregator",
    broker=settings.redis_url,
    include=["app.workers.tasks.gmail"],
)
celery_app.conf.update(
    beat_schedule=BEAT_SCHEDULE,
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
)
