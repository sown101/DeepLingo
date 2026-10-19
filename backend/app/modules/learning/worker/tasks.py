"""M1 S7b: retention of the learner's practice log and companion memory (and, M1 S7d, looked-up words).

Expired rows are already unreadable (row policy and every service read filter on expiry); this
deletes them for every learner, including learners who never come back, in bounded batches.
"""
import logging

from app.platform.celery import celery_app
from app.platform.supabase import supabase_service

logger = logging.getLogger(__name__)

PURGE_BATCH = 1000
MAX_BATCHES = 5


@celery_app.task(name="deeplingo.purge_expired_learner_data")
def purge_expired_learner_data():
    if supabase_service is None:
        raise RuntimeError("Supabase service client is not configured")
    totals = {"practice_events": 0, "companion_memory": 0, "looked_up": 0}
    for _ in range(MAX_BATCHES):
        result = supabase_service.schema("v3").rpc("purge_expired_learner_data", {"p_limit": PURGE_BATCH}).execute()
        deleted = result.data or {}
        for key in totals:
            totals[key] += int(deleted.get(key, 0))
        if all(int(deleted.get(key, 0)) < PURGE_BATCH for key in totals):
            break
    logger.info("Learner data purge practice_events=%s companion_memory=%s looked_up=%s",
                totals["practice_events"], totals["companion_memory"], totals["looked_up"])
    return totals
