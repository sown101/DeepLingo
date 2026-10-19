"""M1 S7: pilot measurement from the practice log (pure functions; the CLI loads the rows).

A session is a run of practice events of one learner in one Library video with no pause longer than
SESSION_GAP, closed by its summary (the same rule the end-of-session summary uses). It "went all the
way" when the learner chose a part, used a tool or had three companion turns, and asked for the
summary: that is the `completed` flag the server stored with the summary.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.modules.learning.domain.practice_log import SESSION_GAP, PracticeEvent, PracticeKind, TOOL_KINDS
from scripts.learning.pilot.usage_log import Price, UsageLine, cost

# Usage logged a little after the last practice event (the model reply) still belongs to the session.
USAGE_GRACE = timedelta(minutes=5)
SESSION_SCOPES = ("companion", "lookup")


@dataclass
class Session:
    user_id: UUID
    library_item_id: UUID
    events: list[PracticeEvent] = field(default_factory=list)

    @property
    def started_at(self) -> datetime:
        return self.events[0].created_at

    @property
    def ended_at(self) -> datetime:
        return self.events[-1].created_at

    def has(self, kind: PracticeKind) -> bool:
        return any(event.kind == kind for event in self.events)

    @property
    def summary(self) -> PracticeEvent | None:
        return next((event for event in self.events if event.kind == PracticeKind.SESSION_SUMMARIZED), None)

    @property
    def completed(self) -> bool:
        return self.summary is not None and self.summary.payload.get("completed") is True

    @property
    def used_tool(self) -> bool:
        return any(event.kind in TOOL_KINDS for event in self.events)

    @property
    def companion_turns(self) -> int:
        return sum(1 for event in self.events if event.kind == PracticeKind.COMPANION_TURN)


def sessions_of(events: list[PracticeEvent]) -> list[Session]:
    by_video: dict[tuple[UUID, UUID], list[PracticeEvent]] = defaultdict(list)
    for event in events:
        if event.created_at is not None:
            by_video[(event.user_id, event.library_item_id)].append(event)
    sessions: list[Session] = []
    for (user_id, item_id), rows in by_video.items():
        current: Session | None = None
        for event in sorted(rows, key=lambda row: row.created_at):
            if (current is None or event.created_at - current.ended_at > SESSION_GAP
                    or current.events[-1].kind == PracticeKind.SESSION_SUMMARIZED):
                current = Session(user_id, item_id)
                sessions.append(current)
            current.events.append(event)
    return sorted(sessions, key=lambda session: session.started_at)


def learner_label(user_id: UUID, salt: str) -> str:
    """A stable pseudonym for the report; the raw ID is never printed."""
    return "L-" + hashlib.sha256(f"{salt}:{user_id}".encode()).hexdigest()[:8]


def session_cost(session: Session, usage: list[UsageLine], prices: dict[str, Price]) -> float | None:
    """Companion and word-lookup calls of this video during the session. None when unpriced."""
    total = 0.0
    item = str(session.library_item_id)
    for line in usage:
        if (line.scope_kind in SESSION_SCOPES and line.scope_id == item and line.at is not None
                and session.started_at - USAGE_GRACE <= line.at <= session.ended_at + USAGE_GRACE):
            amount = cost(line, prices)
            if amount is None:
                return None
            total += amount
    return total


def region_costs(usage: list[UsageLine], prices: dict[str, Price]) -> dict[str, float | None]:
    """Preparation cost of each region (extraction, enrichment, questions): shared content, so it is
    counted once per new region, not per session."""
    totals: dict[str, float | None] = defaultdict(float)
    for line in usage:
        if line.scope_kind != "region_preparation" or line.scope_id is None:
            continue
        amount = cost(line, prices)
        totals[line.scope_id] = None if amount is None or totals[line.scope_id] is None \
            else totals[line.scope_id] + amount
    return dict(totals)


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def pilot_report(events: list[PracticeEvent], *, video_language: dict[UUID, str], salt: str,
                 usage: list[UsageLine] | None = None, prices: dict[str, Price] | None = None,
                 min_sessions: int = 3) -> dict:
    """The M1 pilot gates (spec section 5) as numbers; judgement stays with the owner."""
    sessions = sessions_of(events)
    per_learner: dict[str, dict] = {}
    for session in sessions:
        label = learner_label(session.user_id, salt)
        row = per_learner.setdefault(label, {"sessions": 0, "completed": 0, "videos": set()})
        row["sessions"] += 1
        row["completed"] += int(session.completed)
        row["videos"].add(str(session.library_item_id))
    completed = [session for session in sessions if session.completed]
    zh_videos = {session.library_item_id for session in completed
                 if video_language.get(session.library_item_id, "").split("-")[0] == "zh"}
    report = {
        "sessions": len(sessions),
        "learners": len(per_learner),
        "learners_with_min_sessions": sum(1 for row in per_learner.values() if row["sessions"] >= min_sessions),
        "completed_sessions": len(completed),
        "completion_rate": round(len(completed) / len(sessions), 3) if sessions else None,
        "funnel": {
            "chose_part": sum(1 for session in sessions if session.has(PracticeKind.REGION_OPENED)),
            "used_tool": sum(1 for session in sessions if session.used_tool),
            "companion_3_turns": sum(1 for session in sessions if session.companion_turns >= 3),
            "summarized": sum(1 for session in sessions if session.summary is not None),
            "completed": len(completed),
        },
        "zh_videos_completed": len(zh_videos),
        "per_learner": {label: {"sessions": row["sessions"], "completed": row["completed"],
                                "videos": len(row["videos"])} for label, row in sorted(per_learner.items())},
    }
    if usage is not None and prices is not None:
        costs = [session_cost(session, usage, prices) for session in sessions]
        priced = [value for value in costs if value is not None]
        regions = region_costs(usage, prices)
        region_values = [value for value in regions.values() if value is not None]
        report["cost_usd"] = {
            "sessions_priced": len(priced),
            "sessions_unpriced": len(costs) - len(priced),
            "session_mean": round(sum(priced) / len(priced), 5) if priced else None,
            "session_p95": round(_percentile(priced, 0.95), 5) if priced else None,
            "session_max": round(max(priced), 5) if priced else None,
            "session_cap": 0.03,
            "sessions_over_cap": sum(1 for value in priced if value > 0.03),
            "regions": len(regions),
            "region_mean": round(sum(region_values) / len(region_values), 5) if region_values else None,
            "region_max": round(max(region_values), 5) if region_values else None,
            "unscoped_calls": sum(1 for line in usage if line.scope_kind == "none"),
        }
    return report
