from celery import Celery
from celery.signals import worker_process_shutdown

from app.core.config import settings


celery_app = Celery("deeplingo", broker=settings.REDIS_URL or None)
celery_app.conf.update(
    imports=("app.workers.video_processor", "app.workers.v3_content_processor"),
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=1800,
    task_soft_time_limit=1500,
    worker_concurrency=2,
    worker_pool="prefork",  # Supported Content runtime: Linux; Windows threads unqualified.
    worker_prefetch_multiplier=1,
    beat_schedule={
        "reconcile-content-work-intents": {
            "task": "deeplingo.reconcile_content_work_intents",
            "schedule": 60.0,
        },
    },
)


@worker_process_shutdown.connect
def close_worker_process_clients(**kwargs):
    from app.db.supabase import close_process_clients
    close_process_clients()
