"""M1 S7: pilot measurement from the practice log (pure functions; the CLI loads the rows).

A session is a run of practice events of one learner in one Library video with no pause longer than
SESSION_GAP, closed by its summary (the same rule the end-of-session summary uses). It "went all the
way" when the learner chose a part, used a tool or had three companion turns, and asked for the
summary: that is the `completed` flag the server stored with the summary.

Note: This tool cannot detect model calls that completely failed to log or never appeared in the log.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.modules.learning.domain.practice_log import SESSION_GAP, PracticeEvent, PracticeKind, TOOL_KINDS
from scripts.learning.pilot.usage_log import Price, UsageLine, cost, has_price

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


def _distance(session: Session, at: datetime) -> timedelta:
    if at < session.started_at:
        return session.started_at - at
    return at - session.ended_at if at > session.ended_at else timedelta(0)


def assign_usage(sessions: list[Session], usage: list[UsageLine]) -> dict[int, list[UsageLine]]:
    """M1 S7b: each companion or lookup call belongs to at most one session: the session of that
    video it falls in, else the nearest one within USAGE_GRACE. Keys are indexes into `sessions`."""
    by_item: dict[str, list[int]] = defaultdict(list)
    for index, session in enumerate(sessions):
        by_item[str(session.library_item_id)].append(index)
    assigned: dict[int, list[UsageLine]] = defaultdict(list)
    for line in usage:
        if line.scope_kind not in SESSION_SCOPES or line.scope_id is None or line.at is None:
            continue
        candidates = [(_distance(sessions[index], line.at), sessions[index].started_at, index)
                      for index in by_item.get(line.scope_id, [])]
        candidates = [candidate for candidate in candidates if candidate[0] <= USAGE_GRACE]
        if candidates:
            assigned[min(candidates)[2]].append(line)
    return assigned


def session_cost(session: Session, lines: list[UsageLine], prices: dict[str, Price]) -> float | None:
    """Cost of the calls assigned to this session. None when any call lacks a price or tokens, or
    when the session had companion turns but no companion call was logged (missing data, not a free session)."""
    if session.companion_turns and not any(line.scope_kind == "companion" for line in lines):
        return None
    total = 0.0
    for line in lines:
        amount = cost(line, prices)
        if amount is None:
            return None
        total += amount
    return total


def session_cost_computed(session: Session, lines: list[UsageLine], prices: dict[str, Price]) -> float | None:
    """Sum of priced calls for this session, or None if no calls could be priced."""
    priced = [cost(line, prices) for line in lines]
    valid = [v for v in priced if v is not None]
    return sum(valid) if valid else None


def session_unpriced_reasons(session: Session, lines: list[UsageLine], prices: dict[str, Price]) -> list[str]:
    """Reasons why this session cannot be fully priced (if any)."""
    reasons: list[str] = []
    if session.companion_turns and not any(line.scope_kind == "companion" for line in lines):
        reasons.append("missing_usage")
    if any(line.missing_tokens for line in lines):
        reasons.append("missing_tokens")
    if any(getattr(line, "invalid_tokens", ()) for line in lines):
        reasons.append("invalid_tokens")
    if any(not has_price(line, prices) for line in lines):
        reasons.append("missing_price")
    return reasons


def region_costs(usage: list[UsageLine], prices: dict[str, Price]) -> dict[str, float | None]:
    """Preparation cost of each region (extraction, enrichment, questions): shared content, so it is
    counted once per new region, not per session. Returns None for a region if any of its calls
    lacked tokens or a price."""
    totals: dict[str, float | None] = defaultdict(float)
    for line in usage:
        if line.scope_kind != "region_preparation" or line.scope_id is None:
            continue
        amount = cost(line, prices)
        if amount is None or totals[line.scope_id] is None:
            totals[line.scope_id] = None
        else:
            totals[line.scope_id] += amount
    return dict(totals)


def region_costs_computed(usage: list[UsageLine], prices: dict[str, Price]) -> dict[str, float | None]:
    """Sum of priced calls for each region, or None if no calls were priced for that region."""
    totals: dict[str, float] = defaultdict(float)
    has_priced: dict[str, bool] = defaultdict(bool)
    for line in usage:
        if line.scope_kind != "region_preparation" or line.scope_id is None:
            continue
        amount = cost(line, prices)
        if amount is not None:
            totals[line.scope_id] += amount
            has_priced[line.scope_id] = True
        elif line.scope_id not in has_priced:
            has_priced[line.scope_id] = False
    return {rid: (totals[rid] if has_priced[rid] else None) for rid in has_priced}


def region_unpriced_reasons(usage: list[UsageLine], prices: dict[str, Price]) -> dict[str, list[str]]:
    """Reasons why regions could not be fully priced."""
    reasons: dict[str, set[str]] = defaultdict(set)
    for line in usage:
        if line.scope_kind != "region_preparation" or line.scope_id is None:
            continue
        rid = line.scope_id
        if line.missing_tokens:
            reasons[rid].add("missing_tokens")
        if getattr(line, "invalid_tokens", ()):
            reasons[rid].add("invalid_tokens")
        if not has_price(line, prices):
            reasons[rid].add("missing_price")
    return {rid: sorted(r) for rid, r in reasons.items() if r}


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def pilot_report(events: list[PracticeEvent], *, videos: dict[UUID, tuple[UUID, str]], salt: str,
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
    # Distinct videos, not Library items: three learners finishing one video count once.
    zh_videos = {videos[session.library_item_id][0] for session in completed
                 if session.library_item_id in videos
                 and videos[session.library_item_id][1].split("-")[0] == "zh"}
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
        malformed = getattr(usage, "malformed_lines", 0)
        assigned = assign_usage(sessions, usage)
        costs = [session_cost(session, assigned.get(index, []), prices) for index, session in enumerate(sessions)]
        priced = [value for value in costs if value is not None]
        unpriced_count = len(costs) - len(priced)

        unpriced_reasons_count: dict[str, int] = defaultdict(int)
        for index, session in enumerate(sessions):
            if costs[index] is None:
                for reason in session_unpriced_reasons(session, assigned.get(index, []), prices):
                    unpriced_reasons_count[reason] += 1

        regions = region_costs(usage, prices)
        region_values = [value for value in regions.values() if value is not None]
        unpriced_regions_count = len(regions) - len(region_values)
        reg_reasons_map = region_unpriced_reasons(usage, prices)
        reg_unpriced_reasons_count: dict[str, int] = defaultdict(int)
        for r_list in reg_reasons_map.values():
            for r in r_list:
                reg_unpriced_reasons_count[r] += 1

        session_item_ids = {str(session.library_item_id) for session in sessions}
        unassigned_session_calls = 0
        unassigned_missing_time = 0
        unassigned_missing_scope = 0
        unassigned_affects_sessions = False

        for line in usage:
            is_session_scope = line.scope_kind in SESSION_SCOPES
            corrupted_scope = line.scope_kind not in ("companion", "lookup", "region_preparation", "none")
            missing_time = (line.at is None or "at" in getattr(line, "invalid_tokens", ()))
            missing_scope = (line.scope_id is None or "scope" in getattr(line, "invalid_tokens", ()))

            if is_session_scope and (missing_time or missing_scope):
                unassigned_session_calls += 1
                if missing_time:
                    unassigned_missing_time += 1
                if missing_scope:
                    unassigned_missing_scope += 1
                if line.scope_id is None or line.scope_id in session_item_ids:
                    unassigned_affects_sessions = True
            elif corrupted_scope:
                unassigned_session_calls += 1
                unassigned_missing_scope += 1
                unassigned_affects_sessions = True

        session_mean = round(sum(priced) / len(priced), 5) if priced else None
        session_p95 = round(_percentile(priced, 0.95), 5) if priced else None
        session_max = round(max(priced), 5) if priced else None
        sessions_over_cap = sum(1 for value in priced if value > 0.03)

        # Cannot conclude cost target met if any sessions were unpriced, any lines were malformed,
        # or any unassigned session calls could affect the evaluated sessions!
        session_target_met: bool | None = None
        if len(costs) > 0 and unpriced_count == 0 and malformed == 0 and not unassigned_affects_sessions:
            session_target_met = bool(priced and (session_p95 is not None and session_p95 <= 0.03) and sessions_over_cap == 0)

        report["cost_usd"] = {
            "sessions_priced": len(priced),
            "sessions_unpriced": unpriced_count,
            "sessions_missing_usage": unpriced_reasons_count["missing_usage"],
            "sessions_missing_tokens": unpriced_reasons_count["missing_tokens"],
            "sessions_invalid_tokens": unpriced_reasons_count["invalid_tokens"],
            "sessions_missing_price": unpriced_reasons_count["missing_price"],
            "sessions_unpriced_reasons": dict(unpriced_reasons_count),
            "session_mean": session_mean,
            "session_p95": session_p95,
            "session_max": session_max,
            "session_cap": 0.03,
            "sessions_over_cap": sessions_over_cap,
            "session_target_met": session_target_met,
            "regions": len(regions),
            "regions_priced": len(region_values),
            "regions_unpriced": unpriced_regions_count,
            "regions_missing_price": reg_unpriced_reasons_count["missing_price"],
            "regions_missing_tokens": reg_unpriced_reasons_count["missing_tokens"],
            "regions_invalid_tokens": reg_unpriced_reasons_count["invalid_tokens"],
            "regions_unpriced_reasons": dict(reg_unpriced_reasons_count),
            "region_mean": round(sum(region_values) / len(region_values), 5) if region_values else None,
            "region_max": round(max(region_values), 5) if region_values else None,
            "malformed_llm_usage_lines": malformed,
            "unassigned_session_calls": unassigned_session_calls,
            "unassigned_session_calls_missing_time": unassigned_missing_time,
            "unassigned_session_calls_missing_scope": unassigned_missing_scope,
            "unscoped_calls": sum(1 for line in usage if line.scope_kind == "none"),
        }
    return report
