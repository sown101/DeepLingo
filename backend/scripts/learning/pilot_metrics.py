"""M1 S7 pilot measurement: sessions, completion funnel, Chinese videos and cost.

Read-only. Reads the practice log, Library items and video languages with the service client, and
optionally prices `llm_usage` log lines (`--usage-log`, `--price model=in,out` in USD per 1M tokens).
Learners appear only as salted pseudonyms. Refuses ENVIRONMENT=production. The report is printed and
saved to `backend/.qualification_runs/pilot_metrics_<time>.json` (git-ignored, local only).

Note: This tool cannot detect model calls that completely failed to log or never appeared in the log.

    venv/Scripts/python.exe -m scripts.learning.pilot_metrics --days 14 \
        --usage-log app.log worker.log --price gemini-2.5-flash=0.30,2.50
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from app.modules.learning.infrastructure.practice_events import _event
from app.platform.config import settings
from scripts.learning.pilot.metrics import pilot_report
from scripts.learning.pilot.usage_log import UsageBatch, parse_prices, read_usage

PAGE = 1000
OUT_DIR = Path(__file__).resolve().parents[2] / ".qualification_runs"


def _rows(table, *, since: datetime) -> list[dict]:
    rows: list[dict] = []
    while True:
        page = (table.select("*").gte("created_at", since.isoformat()).order("created_at")
                .range(len(rows), len(rows) + PAGE - 1).execute().data or [])
        rows.extend(page)
        if len(page) < PAGE:
            return rows


def _videos(client, item_ids: set[UUID]) -> dict[UUID, tuple[UUID, str]]:
    """Library item -> (video, original language): the pilot counts distinct videos."""
    if not item_ids:
        return {}
    items = (client.table("learner_videos").select("id,video_id")
             .in_("id", [str(item) for item in item_ids]).execute().data or [])
    video_ids = sorted({row["video_id"] for row in items})
    videos = (client.table("videos").select("id,original_language_code")
              .in_("id", video_ids).execute().data or []) if video_ids else []
    language = {row["id"]: row.get("original_language_code") or "" for row in videos}
    return {UUID(row["id"]): (UUID(row["video_id"]), language.get(row["video_id"], "")) for row in items}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=14, help="pilot window, ending now")
    parser.add_argument("--min-sessions", type=int, default=3)
    parser.add_argument("--usage-log", nargs="*", type=Path, default=[], help="log files with llm_usage lines")
    parser.add_argument("--price", nargs="*", default=[], help="model=input,output USD per 1M tokens; * = any")
    parser.add_argument("--salt", help="pseudonym salt; random per run unless given")
    args = parser.parse_args()
    try:
        prices = parse_prices(args.price) if args.price else None
    except ValueError as exc:
        parser.error(f"--price: {exc}")
    if settings.ENVIRONMENT == "production":
        print("refused: pilot measurement runs on a non-production environment only")
        return 2
    from app.platform.supabase import supabase_service
    if supabase_service is None:
        print("refused: the service client is not configured")
        return 2

    client = supabase_service.schema("v3")
    since = datetime.now(UTC) - timedelta(days=args.days)
    events = [_event(row) for row in _rows(client.table("learner_practice_events"), since=since)]
    videos = _videos(client, {event.library_item_id for event in events})
    usage = read_usage(args.usage_log) if args.usage_log else None
    if usage is not None:
        malformed = getattr(usage, "malformed_lines", 0)
        usage = UsageBatch([line for line in usage if line.at is None or line.at >= since], malformed_lines=malformed)
    report = pilot_report(
        events, videos=videos, salt=args.salt or secrets.token_hex(8),
        usage=usage, prices=prices, min_sessions=args.min_sessions,
    )
    report = {"window_days": args.days, "generated_at": datetime.now(UTC).isoformat(), **report}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"pilot_metrics_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
