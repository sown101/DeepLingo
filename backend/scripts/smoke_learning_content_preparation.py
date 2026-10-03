"""Guarded development-only real provider preparation of persisted YouTube content.

This exercises the worker's claimed service without seeding LearningObjects.
It does not substitute for the separate broker-delivery import smoke.
"""

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.supabase import supabase_service  # noqa: E402
from app.domain.services.learning_content_preparation import LEARNING_PREPARATION_VERSION  # noqa: E402
from app.repositories.v3.learning_objects import LearningObjectRepository  # noqa: E402
from app.repositories.v3.videos import VideoRepository  # noqa: E402
from app.services.content.learning_factory import build_learning_content_preparation_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video_id", type=UUID)
    parser.add_argument("--max-segments", type=int, default=2)
    args = parser.parse_args()
    actual = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    expected = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "")
    if (settings.ENVIRONMENT != "development"
            or os.getenv("ALLOW_DEV_LEARNING_PREPARATION") != "true"
            or not expected or not secrets.compare_digest(actual, expected)
            or supabase_service is None):
        raise RuntimeError("Guarded development project and explicit preparation flag required")
    videos = VideoRepository(supabase_service)
    objects = LearningObjectRepository(supabase_service)
    before = {row.id for row in objects.list_for_video(args.video_id)}
    claimed = videos.claim_learning_preparation(
        args.video_id, version=LEARNING_PREPARATION_VERSION,
    )
    if claimed is None:
        current = videos.get_by_id(args.video_id)
        print("SMOKE_RESULT " + json.dumps({
            "claimed": False, "learning_status": current.learning_status if current else "missing",
        }))
        return 1
    try:
        service = build_learning_content_preparation_service(supabase_service)
        service.max_segments = args.max_segments
        outcome = service.prepare_claimed(args.video_id)
    except Exception as exc:
        videos.finish_learning_preparation(
            args.video_id, status="failed", usable_count=0,
            support_language_code=None, failure_code="preparation_failed", retryable=True,
        )
        print("SMOKE_RESULT " + json.dumps({"status": "failed", "failure_type": type(exc).__name__}))
        return 1
    after = {row.id for row in objects.list_for_video(args.video_id)}
    print("SMOKE_RESULT " + json.dumps({
        "status": outcome.status,
        "usable_count": outcome.usable_count,
        "partial_failures": outcome.partial_failures,
        "naturally_created_learning_objects": len(after - before),
        "support_language": service.support_language_code,
    }))
    return 0 if outcome.status == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
