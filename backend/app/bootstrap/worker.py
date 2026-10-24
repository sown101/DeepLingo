"""Celery worker composition root: run with ``celery -A app.bootstrap.worker``."""
from celery.signals import after_setup_logger, after_setup_task_logger, worker_process_shutdown

from app.platform.celery import celery_app
from app.platform.config import settings
from app.platform.llm import acceptance as acceptance_run
from app.platform.logging import install_redaction


celery_app.conf.update(
    imports=("app.modules.content.worker.tasks", "app.modules.learning.worker.tasks"),
    beat_schedule={
        "reconcile-content-work-intents": {
            "task": "deeplingo.reconcile_content_work_intents",
            "schedule": 60.0,
        },
        # M1 S7b: 90-day retention of the practice log and companion memory, for every learner.
        "purge-expired-learner-data": {
            "task": "deeplingo.purge_expired_learner_data",
            "schedule": 3600.0,
        },
    },
)

# M1 acceptance run: after the schedule above, so a run that is on replaces it (it runs no beat schedule).
acceptance_run.configure_from_settings(settings)


@worker_process_shutdown.connect
def close_worker_process_clients(**kwargs):
    from app.platform.supabase import close_process_clients
    close_process_clients()


@after_setup_logger.connect
@after_setup_task_logger.connect
def redact_worker_logs(logger=None, **kwargs):
    # Celery installs its own handlers; wrap them so worker logs get the SEC-07 redaction too.
    install_redaction(logger)
