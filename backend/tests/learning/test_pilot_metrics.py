"""M1 S7: pilot measurement (sessions, funnel, Chinese videos, cost) from the practice log and usage lines."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.modules.learning.domain.practice_log import PracticeEvent, PracticeKind, PracticeOrigin
from scripts.learning.pilot.metrics import learner_label, pilot_report, region_costs, session_cost, sessions_of
from scripts.learning.pilot.usage_log import Price, UsageLine, cost, parse_line, parse_prices

T0 = datetime(2026, 10, 20, 8, 0, tzinfo=UTC)
ANNA, BAO = uuid4(), uuid4()
EN_ITEM, ZH_ITEM = uuid4(), uuid4()
LANG = {EN_ITEM: "en", ZH_ITEM: "zh-CN"}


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


def test_the_report_counts_learners_completion_funnel_and_chinese_videos():
    rows = [*full_session(ANNA, EN_ITEM, 0), *full_session(ANNA, ZH_ITEM, 60), *full_session(ANNA, EN_ITEM, 1440),
            ev(BAO, EN_ITEM, PracticeKind.REGION_OPENED, 0),
            *[ev(BAO, EN_ITEM, PracticeKind.COMPANION_TURN, minute) for minute in (1, 2, 3)],
            ev(BAO, EN_ITEM, PracticeKind.SESSION_SUMMARIZED, 4, completed=True),
            ev(BAO, ZH_ITEM, PracticeKind.REGION_OPENED, 100)]
    report = pilot_report(rows, video_language=LANG, salt="s")
    assert report["sessions"] == 5 and report["learners"] == 2 and report["learners_with_min_sessions"] == 1
    assert report["completed_sessions"] == 4 and report["completion_rate"] == 0.8
    assert report["funnel"] == {"chose_part": 5, "used_tool": 3, "companion_3_turns": 1, "summarized": 4,
                                "completed": 4}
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


def test_session_cost_counts_this_videos_companion_and_lookups_within_the_session_only():
    session = sessions_of(full_session(ANNA, EN_ITEM, 0))[0]
    prices = {"m": Price(0.01, 0.0)}
    lines = [usage("companion", EN_ITEM, 3), usage("lookup", EN_ITEM, 14),        # 14 is within the 5-min grace
             usage("companion", EN_ITEM, 40), usage("companion", ZH_ITEM, 3),   # later, or another video
             usage("region_preparation", uuid4(), 3)]                           # shared content, not the session
    assert session_cost(session, lines, prices) == 0.02
    assert session_cost(session, lines, {}) is None


def test_region_cost_adds_every_call_of_a_region_and_the_report_compares_with_the_cap():
    region = uuid4()
    lines = [usage("region_preparation", region, 1), usage("region_preparation", region, 2),
             usage("companion", EN_ITEM, 3, prompt=4_000_000)]
    prices = {"m": Price(0.01, 0.0)}
    assert region_costs(lines, prices) == {str(region): 0.02}
    report = pilot_report(full_session(ANNA, EN_ITEM, 0), video_language=LANG, salt="s", usage=lines, prices=prices)
    assert report["cost_usd"]["session_mean"] == 0.04 and report["cost_usd"]["sessions_over_cap"] == 1
    assert report["cost_usd"]["regions"] == 1 and report["cost_usd"]["region_mean"] == 0.02
