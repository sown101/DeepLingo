"""Celery worker composition root: run with ``celery -A app.bootstrap.worker``."""
from celery.signals import worker_process_shutdown

from app.platform.celery import celery_app


celery_app.conf.update(
    imports=("app.workers.v3_content_processor",),
    beat_schedule={
        "reconcile-content-work-intents": {
            "task": "deeplingo.reconcile_content_work_intents",
            "schedule": 60.0,
        },
    },
)


@worker_process_shutdown.connect
def close_worker_process_clients(**kwargs):
    from app.platform.supabase import close_process_clients
    close_process_clients()
