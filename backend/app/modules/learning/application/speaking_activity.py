"""Recording that a speaking session happened (PRD FR-4.2): best effort, never breaks the practice."""
from __future__ import annotations

import logging
from uuid import UUID

logger = logging.getLogger(__name__)


def record_pronunciation(scores, user_id: UUID, *, language_code: str, source: str, results) -> None:
    """One row per practice: average scores and weak words. Never audio or what was said; a failure is not the learner's."""
    if scores is None or not results:
        return
    try:
        average = lambda name: round(sum(getattr(item.scores, name) for item in results) / len(results), 1)
        weak = [word.word for item in results for word in item.words if word.accuracy < 60]
        scores.record(user_id, language_code=language_code, source=source, pronunciation=average("pronunciation"),
                      accuracy=average("accuracy"), fluency=average("fluency"), weak_words=list(dict.fromkeys(weak))[:10])
    except Exception as exc:
        logger.warning("pronunciation score not recorded error=%s", type(exc).__name__)


def pronunciation_progress(rows: list[dict]) -> dict:
    """Daily average scores (oldest first) and the words most often weak."""
    days: dict[str, list[dict]] = {}
    weak: dict[str, int] = {}
    for row in rows:
        days.setdefault(str(row["occurred_at"])[:10], []).append(row)
        for word in row.get("weak_words") or []:
            weak[word] = weak.get(word, 0) + 1
    mean = lambda items, name: round(sum(float(item[name]) for item in items) / len(items), 1)
    return {"days": [{"date": day, "pronunciation": mean(items, "pronunciation"), "accuracy": mean(items, "accuracy"),
                      "fluency": mean(items, "fluency"), "sessions": len(items)} for day, items in sorted(days.items())],
            "weak_words": [word for word, _ in sorted(weak.items(), key=lambda pair: (-pair[1], pair[0]))[:10]]}


def record_activity(activity, user_id: UUID, *, language_code: str, source: str, seconds: int,
                    turns: int = 0, reuse_words=()) -> None:
    if activity is None:
        return
    try:
        extra = {"turns": turns, "reuse_words": list(reuse_words)} if (turns or reuse_words) else {}
        activity.record(user_id, language_code=language_code, source=source, seconds=seconds, **extra)
    except Exception as exc:
        logger.warning("speaking activity not recorded error=%s", type(exc).__name__)
