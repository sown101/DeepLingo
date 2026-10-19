"""M1 S7: pilot measurement (sessions, funnel, Chinese videos, cost) from the practice log and usage lines."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.modules.learning.domain.practice_log import PracticeEvent, PracticeKind, PracticeOrigin
from scripts.learning.pilot.metrics import (
    assign_usage,
    learner_label,
    pilot_report,
    region_costs,
    session_cost,
    sessions_of,
)
from scripts.learning.pilot.usage_log import Price, UsageLine, cost, parse_line, parse_prices

T0 = datetime(2026, 10, 20, 8, 0, tzinfo=UTC)
ANNA, BAO = uuid4(), uuid4()
EN_ITEM, ZH_ITEM, ZH_ITEM_BAO = uuid4(), uuid4(), uuid4()
EN_VIDEO, ZH_VIDEO = uuid4(), uuid4()
# Anna and Bao saved the same Chinese video: two Library items, one video.
VIDEOS = {EN_ITEM: (EN_VIDEO, "en"), ZH_ITEM: (ZH_VIDEO, "zh-CN"), ZH_ITEM_BAO: (ZH_VIDEO, "zh")}


def ev(user, item, kind, minute, **payload):
    return PracticeEvent(id=uuid4(), user_id=user, library_item_id=item, kind=kind, origin=PracticeOrigin.OBSERVED,
                         transcript_id=uuid4(), segment_id=uuid4(), payload=payload,
                         created_at=T0 + timedelta(minutes=minute))


def full_session(user, item, start):
    return [ev(user, item, PracticeKind.REGION_OPENED, start), ev(user, item, PracticeKind.DICTATION_CHECKED, start + 5),
            ev(user, item, PracticeKind.SESSION_SUMMARIZED, start + 10, completed=True)]


def test_sessions_split_on_a_long_pause_or_a_summary_per_learner_and_video():
    rows = [*full_session(ANNA, EN_ITEM, 0),
            ev(ANNA, EN_ITEM, PracticeKind.WORD_LOOKUP, 12),            # after the summary: a new session
            ev(ANNA, EN_ITEM, PracticeKind.WORD_LOOKUP, 120),           # after a pause: another one
            ev(ANNA, ZH_ITEM, PracticeKind.COMPANION_TURN, 5)]          # another video: its own session
    sessions = sessions_of(rows)
    assert [len(session.events) for session in sessions] == [3, 1, 1, 1]
    assert [session.completed for session in sessions] == [True, False, False, False]


def test_the_report_counts_learners_completion_funnel_and_distinct_chinese_videos():
    rows = [*full_session(ANNA, EN_ITEM, 0), *full_session(ANNA, ZH_ITEM, 60), *full_session(ANNA, EN_ITEM, 1440),
            *full_session(BAO, ZH_ITEM_BAO, 200),
            ev(BAO, EN_ITEM, PracticeKind.REGION_OPENED, 0),
            *[ev(BAO, EN_ITEM, PracticeKind.COMPANION_TURN, minute) for minute in (1, 2, 3)],
            ev(BAO, EN_ITEM, PracticeKind.SESSION_SUMMARIZED, 4, completed=True)]
    report = pilot_report(rows, videos=VIDEOS, salt="s")
    assert report["sessions"] == 5 and report["learners"] == 2 and report["learners_with_min_sessions"] == 1
    assert report["completed_sessions"] == 5 and report["completion_rate"] == 1.0
    assert report["funnel"]["used_tool"] == 4 and report["funnel"]["companion_3_turns"] == 1
    # Two learners finished the same Chinese video: one video, not two.
    assert report["zh_videos_completed"] == 1
    assert report["per_learner"][learner_label(ANNA, "s")] == {"sessions": 3, "completed": 3, "videos": 2}
    assert str(ANNA) not in str(report) and "cost_usd" not in report


def test_usage_lines_parse_with_and_without_a_scope():
    new = parse_line("2026-10-20 08:01:00 - app - INFO - llm_usage provider=openai_compatible model=gemini-x "
                     "response_model=CompanionTurnOutput prompt_tokens=1200 completion_tokens=150 "
                     f"reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:01:00Z")
    assert new.scope_kind == "companion" and new.scope_id == str(EN_ITEM) and new.at == T0 + timedelta(minutes=1)
    assert (new.prompt_tokens, new.completion_tokens) == (1200, 150)
    old = parse_line("llm_usage provider=p model=m response_model=R prompt_tokens=5 completion_tokens=None "
                     "reasoning_tokens=None")
    assert old.scope_kind == "none" and old.at is None and old.completion_tokens == 0
    assert parse_line("companion_trace phase=turn") is None
    prices = parse_prices(["gemini-x=0.30,2.50", "*=1,1"])
    assert cost(new, prices) == (1200 * 0.30 + 150 * 2.50) / 1_000_000
    assert cost(old, {}) is None


def usage(kind, scope_id, minute, prompt=1_000_000, completion=0, model="m"):
    return UsageLine(model=model, response_model="R", prompt_tokens=prompt, completion_tokens=completion,
                     scope_kind=kind, scope_id=str(scope_id), at=T0 + timedelta(minutes=minute))


def test_each_call_is_charged_to_one_session_of_its_video():
    # Two sessions of one video 12 minutes apart: their 5-minute margins do not overlap a call
    # inside either session, and a call between them goes to the nearer one only.
    first = full_session(ANNA, EN_ITEM, 0)                  # 0..10
    second = [ev(ANNA, EN_ITEM, PracticeKind.REGION_OPENED, 22), ev(ANNA, EN_ITEM, PracticeKind.WORD_LOOKUP, 25)]
    sessions = sessions_of([*first, *second])
    lines = [usage("companion", EN_ITEM, 3), usage("lookup", EN_ITEM, 14),     # 14: 4 after the first, 8 before
             usage("lookup", EN_ITEM, 24), usage("companion", ZH_ITEM, 3),     # another video: no session here
             usage("companion", EN_ITEM, 60), usage("region_preparation", uuid4(), 3)]
    assigned = assign_usage(sessions, lines)
    assert [line.at.minute for line in assigned[0]] == [3, 14] and [line.at.minute for line in assigned[1]] == [24]
    total = sum(len(rows) for rows in assigned.values())
    assert total == 3  # every call at most once; the late, foreign and region calls are not session cost
    prices = {"m": Price(0.01, 0.0)}
    assert session_cost(sessions[0], assigned[0], prices) == 0.02
    assert session_cost(sessions[0], assigned[0], {}) is None


def test_a_session_with_companion_turns_but_no_logged_call_is_missing_not_free():
    rows = [ev(ANNA, EN_ITEM, PracticeKind.REGION_OPENED, 0), ev(ANNA, EN_ITEM, PracticeKind.COMPANION_TURN, 1)]
    session = sessions_of(rows)[0]
    assert session_cost(session, [], {"m": Price(0.01, 0.0)}) is None
    report = pilot_report(rows, videos=VIDEOS, salt="s", usage=[], prices={"m": Price(0.01, 0.0)})
    assert report["cost_usd"]["sessions_missing_usage"] == 1 and report["cost_usd"]["sessions_priced"] == 0


def test_region_cost_adds_every_call_of_a_region_and_the_report_compares_with_the_cap():
    region = uuid4()
    lines = [usage("region_preparation", region, 1), usage("region_preparation", region, 2),
             usage("companion", EN_ITEM, 3, prompt=4_000_000)]
    prices = {"m": Price(0.01, 0.0)}
    assert region_costs(lines, prices) == {str(region): 0.02}
    report = pilot_report(full_session(ANNA, EN_ITEM, 0), videos=VIDEOS, salt="s", usage=lines, prices=prices)
    assert report["cost_usd"]["session_mean"] == 0.04 and report["cost_usd"]["sessions_over_cap"] == 1
    assert report["cost_usd"]["regions"] == 1 and report["cost_usd"]["region_mean"] == 0.02
