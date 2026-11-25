"""Compare a real PostgreSQL result with the Python Progress reference.

From backend, pipe psql -XqAt output from progress_totals_parity.sql (a disposable database) to
python -m tests.postgres.progress_totals_parity.
"""

import json
import sys
from datetime import datetime

from app.modules.progress.domain.models import (
    CardRow, LogRow, PronunciationRow, build_progress, totals_from_rows,
)
from app.modules.progress.infrastructure.repositories import totals_from_json


def at(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check(results: list[dict]) -> None:
    now = at("2026-11-22T17:45Z")
    offset = 420
    logs = [
        LogRow("en", "speaking_session", "done", at("2026-11-22T16:59Z"), seconds=90),
        LogRow("en", "shadowing", "partial", at("2026-11-22T17:01Z"),
               source_type="video_region", source_id="region-1"),
        LogRow("zh", "grammar_exercise", "correct", now, item_type="grammar_point", item_id="grammar-1"),
        LogRow("en", "grammar_lesson", "done", at("2025-11-22T17:45Z"),
               item_type="grammar_point", item_id="grammar-old"),
    ]
    cards = [CardRow("en", "review", now), CardRow("zh", "new", now, eligible=False)]
    scores = [PronunciationRow(now, 85, 80, 90, weak_words=("fixture",))]
    assert len(results) == 3, "Expected unfiltered, English and Chinese PostgreSQL results"
    for language, result in zip((None, "en", "zh"), results):
        expected = totals_from_rows(
            [row for row in logs if language is None or row.language_code == language],
            [card for card in cards if language is None or card.language_code == language],
            scores if language != "zh" else [],
            now=now, utc_offset_minutes=offset,
        )
        actual = totals_from_json(result)
        assert actual.data_languages == expected.data_languages
        args = {"languages": ["en", "zh"], "language": language, "now": now, "utc_offset_minutes": offset}
        assert build_progress(actual, **args) == build_progress(expected, **args), language


if __name__ == "__main__":
    check([json.loads(line) for line in sys.stdin if line.strip()])
