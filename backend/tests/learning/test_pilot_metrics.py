"""M1 S7: pilot measurement (sessions, funnel, Chinese videos, cost) from the practice log and usage lines."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.modules.learning.domain.practice_log import PracticeEvent, PracticeKind, PracticeOrigin
from scripts.learning.pilot.metrics import (
    assign_usage,
    learner_label,
    pilot_report,
    region_costs,
    region_costs_computed,
    region_unpriced_reasons,
    session_cost,
    session_cost_computed,
    session_unpriced_reasons,
    sessions_of,
)
from scripts.learning.pilot.usage_log import Price, UsageLine, cost, parse_line, parse_prices, read_usage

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


def test_missing_tokens_or_price_makes_session_cost_none_and_computes_partial():
    first = full_session(ANNA, EN_ITEM, 0)
    session = sessions_of(first)[0]
    prices = {"m": Price(0.01, 0.0)}

    # Call with missing prompt tokens
    line_missing_prompt = UsageLine("m", "R", 0, 100, "companion", str(EN_ITEM), T0 + timedelta(minutes=3),
                                    missing_tokens=("prompt_tokens",))
    # Valid call
    line_valid = usage("companion", EN_ITEM, 5, prompt=1_000_000)

    # Session cost is undetermined (None) when any call has missing tokens
    assert session_cost(session, [line_valid, line_missing_prompt], prices) is None
    # Partial computed cost is available under session_cost_computed
    assert session_cost_computed(session, [line_valid, line_missing_prompt], prices) == 0.01
    reasons = session_unpriced_reasons(session, [line_valid, line_missing_prompt], prices)
    assert reasons == ["missing_tokens"]

    # Call with unpriced model
    line_unpriced_model = usage("companion", EN_ITEM, 6, model="unknown")
    assert session_cost(session, [line_valid, line_unpriced_model], prices) is None
    assert session_cost_computed(session, [line_valid, line_unpriced_model], prices) == 0.01
    reasons_p = session_unpriced_reasons(session, [line_valid, line_unpriced_model], prices)
    assert reasons_p == ["missing_price"]


def test_missing_tokens_or_price_makes_region_cost_none_and_computes_partial():
    region = uuid4()
    prices = {"m": Price(0.01, 0.0)}

    line_valid = usage("region_preparation", region, 1, prompt=1_000_000)
    line_missing = UsageLine("m", "R", 100, 0, "region_preparation", str(region), T0 + timedelta(minutes=2),
                             missing_tokens=("completion_tokens",))
    lines = [line_valid, line_missing]

    # Full cost is undetermined (None)
    assert region_costs(lines, prices) == {str(region): None}
    # Partial computed cost is preserved
    assert region_costs_computed(lines, prices) == {str(region): 0.01}
    assert region_unpriced_reasons(lines, prices) == {str(region): ["missing_tokens"]}

    # Unpriced model
    line_no_price = usage("region_preparation", region, 3, model="unknown")
    assert region_costs([line_no_price], prices) == {str(region): None}
    assert region_unpriced_reasons([line_no_price], prices) == {str(region): ["missing_price"]}


def test_mixed_group_excludes_unpriced_sessions_from_mean_p95_and_leaves_target_undetermined():
    # 4 sessions:
    # Session 0: complete, cost = 0.02
    # Session 1: complete, cost = 0.02
    # Session 2: call with missing tokens -> unpriced
    # Session 3: companion turns but no usage line -> missing_usage
    s0 = full_session(ANNA, EN_ITEM, 0)
    s1 = full_session(ANNA, ZH_ITEM, 60)
    s2 = full_session(BAO, ZH_ITEM_BAO, 200)
    s3 = [ev(BAO, EN_ITEM, PracticeKind.REGION_OPENED, 400),
          ev(BAO, EN_ITEM, PracticeKind.COMPANION_TURN, 401),
          ev(BAO, EN_ITEM, PracticeKind.SESSION_SUMMARIZED, 405, completed=True)]

    sessions = sessions_of([*s0, *s1, *s2, *s3])
    assert len(sessions) == 4

    lines = [
        # Session 0: 2 calls, each 0.01 -> 0.02
        usage("companion", EN_ITEM, 3, prompt=1_000_000),
        usage("lookup", EN_ITEM, 5, prompt=1_000_000),
        # Session 1: 1 call, 0.02
        usage("companion", ZH_ITEM, 63, prompt=2_000_000),
        # Session 2: 1 valid call (0.01) + 1 call missing tokens
        usage("companion", ZH_ITEM_BAO, 203, prompt=1_000_000),
        UsageLine("m", "R", 0, 100, "lookup", str(ZH_ITEM_BAO), T0 + timedelta(minutes=205),
                  missing_tokens=("prompt_tokens",)),
        # Session 3: no usage lines at all!
    ]
    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report([*s0, *s1, *s2, *s3], videos=VIDEOS, salt="s", usage=lines, prices=prices)
    cost_info = report["cost_usd"]

    # Exclusions: only Session 0 and Session 1 are priced
    assert cost_info["sessions_priced"] == 2
    assert cost_info["sessions_unpriced"] == 2
    # Mean and p95 computed ONLY from the 2 priced sessions (0.02 each -> mean 0.02)
    assert cost_info["session_mean"] == 0.02
    assert cost_info["session_p95"] == 0.02
    assert cost_info["session_max"] == 0.02

    # Reasons reported
    assert cost_info["sessions_missing_tokens"] == 1
    assert cost_info["sessions_missing_usage"] == 1
    assert cost_info["sessions_unpriced_reasons"]["missing_tokens"] == 1
    assert cost_info["sessions_unpriced_reasons"]["missing_usage"] == 1

    # Target conclusion: cannot conclude target met when unpriced sessions exist!
    assert cost_info["session_target_met"] is None


def test_all_sessions_priced_under_cap_evaluates_target_met_true_or_false():
    s0 = full_session(ANNA, EN_ITEM, 0)
    s1 = full_session(ANNA, ZH_ITEM, 60)
    prices = {"m": Price(0.01, 0.0)}

    # Both under 0.03 cap (0.01 each)
    lines_under = [
        usage("companion", EN_ITEM, 3, prompt=1_000_000),
        usage("companion", ZH_ITEM, 63, prompt=1_000_000),
    ]
    rep_under = pilot_report([*s0, *s1], videos=VIDEOS, salt="s", usage=lines_under, prices=prices)
    assert rep_under["cost_usd"]["sessions_unpriced"] == 0
    assert rep_under["cost_usd"]["sessions_over_cap"] == 0
    assert rep_under["cost_usd"]["session_target_met"] is True

    # One exceeds 0.03 cap (0.04)
    lines_over = [
        usage("companion", EN_ITEM, 3, prompt=4_000_000),
        usage("companion", ZH_ITEM, 63, prompt=1_000_000),
    ]
    rep_over = pilot_report([*s0, *s1], videos=VIDEOS, salt="s", usage=lines_over, prices=prices)
    assert rep_over["cost_usd"]["sessions_unpriced"] == 0
    assert rep_over["cost_usd"]["sessions_over_cap"] == 1
    assert rep_over["cost_usd"]["session_target_met"] is False


def test_valid_zero_cost_session_and_calls_included_in_averages():
    # Session without companion turns or model calls (dictation only): legitimately 0 USD
    s_free = [ev(ANNA, EN_ITEM, PracticeKind.REGION_OPENED, 0),
              ev(ANNA, EN_ITEM, PracticeKind.DICTATION_CHECKED, 5),
              ev(ANNA, EN_ITEM, PracticeKind.SESSION_SUMMARIZED, 10, completed=True)]
    # Session with companion call where prompt_tokens=0 and completion_tokens=0: legitimately 0 USD
    s_zero = full_session(BAO, ZH_ITEM_BAO, 60)
    lines = [
        usage("companion", ZH_ITEM_BAO, 63, prompt=0, completion=0),
    ]
    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report([*s_free, *s_zero], videos=VIDEOS, salt="s", usage=lines, prices=prices)
    cost_info = report["cost_usd"]

    assert cost_info["sessions_priced"] == 2
    assert cost_info["sessions_unpriced"] == 0
    assert cost_info["session_mean"] == 0.0
    assert cost_info["session_p95"] == 0.0
    assert cost_info["session_target_met"] is True


def test_parse_prices_shared_validation_rejects_negative_or_nan():
    import pytest
    with pytest.raises(ValueError, match="must be finite and >= 0"):
        parse_prices(["m=-1,1"])
    with pytest.raises(ValueError, match="must be finite and >= 0"):
        parse_prices(["m=nan,1"])
    with pytest.raises(ValueError, match="must be finite and >= 0"):
        parse_prices(["m=inf,1"])
    with pytest.raises(ValueError, match="expected model=input,output"):
        parse_prices(["invalid"])

    valid = parse_prices(["m=0.0,0.0", "*=0.5,1.5"])
    assert valid["m"] == Price(0.0, 0.0)
    assert valid["*"] == Price(0.5, 1.5)


def test_offline_tool_limitation_cannot_detect_calls_absent_from_log():
    """Offline log parsing cannot detect model calls that completely failed to log
    unless practice events in the DB recorded companion activity."""
    # A session with tool use (not companion) and no logged calls has no way to know
    # if an unlogged model call took place.
    rows = [ev(ANNA, EN_ITEM, PracticeKind.REGION_OPENED, 0),
            ev(ANNA, EN_ITEM, PracticeKind.WORD_LOOKUP, 5)]
    session = sessions_of(rows)[0]
    # No companion turns -> session_cost assumes 0 model calls because no usage was logged
    assert session_cost(session, [], {"m": Price(0.01, 0.0)}) == 0.0


def test_end_to_end_log_file_to_pilot_report_with_mixed_valid_and_corrupted_and_empty_tokens(tmp_path):
    """File -> parser -> pilot_report: sessions and regions with mixed valid, empty, negative tokens and malformed lines."""
    s0 = full_session(ANNA, EN_ITEM, 0)  # minute 0..10
    s1 = full_session(ANNA, ZH_ITEM, 60)  # minute 60..70
    region_valid = uuid4()
    region_corrupted = uuid4()

    log_content = "\n".join([
        # Session 0: valid companion call (1,000,000 prompt tokens -> 0.01 USD)
        f"2026-10-20 08:03:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:03:00Z",
        # Session 1: companion call with empty prompt tokens -> missing_tokens
        f"2026-10-20 09:03:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput prompt_tokens= completion_tokens=100 reasoning_tokens=None scope=companion:{ZH_ITEM} at=2026-10-20T09:03:00Z",
        # Region valid: 1,000,000 prompt tokens -> 0.01 USD
        f"2026-10-20 08:02:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=RegionQuestions prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=region_preparation:{region_valid} at=2026-10-20T08:02:00Z",
        # Region corrupted: negative prompt tokens -> missing_tokens & invalid_tokens
        f"2026-10-20 08:04:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=RegionQuestions prompt_tokens=-50 completion_tokens=100 reasoning_tokens=None scope=region_preparation:{region_corrupted} at=2026-10-20T08:04:00Z",
        # Completely corrupted llm_usage line without model or scope
        "2026-10-20 08:05:00 - app - INFO - llm_usage malformed_garbage_without_model_or_scope",
        "",
    ])
    log_path = tmp_path / "mixed_pilot.log"
    log_path.write_text(log_content, encoding="utf-8")

    usage_batch = read_usage([log_path])
    assert len(usage_batch) == 4
    assert usage_batch.malformed_lines == 1

    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report([*s0, *s1], videos=VIDEOS, salt="s", usage=usage_batch, prices=prices)
    cost_info = report["cost_usd"]

    # Session metrics
    assert cost_info["sessions_priced"] == 1
    assert cost_info["sessions_unpriced"] == 1
    assert cost_info["sessions_missing_tokens"] == 1
    assert cost_info["session_mean"] == 0.01
    assert cost_info["session_p95"] == 0.01

    # Region metrics
    assert cost_info["regions"] == 2
    assert cost_info["regions_priced"] == 1
    assert cost_info["regions_unpriced"] == 1
    assert cost_info["regions_missing_tokens"] == 1
    assert cost_info["regions_invalid_tokens"] == 1
    assert cost_info["region_mean"] == 0.01

    # Malformed lines and target
    assert cost_info["malformed_llm_usage_lines"] == 1
    assert cost_info["session_target_met"] is None  # Never concludes target met when data is unpriced or malformed!


def test_end_to_end_log_file_to_pilot_report_with_only_corrupted_lines(tmp_path):
    """File -> parser -> pilot_report: file with only unparseable llm_usage lines tracks malformed count."""
    s0 = [ev(ANNA, EN_ITEM, PracticeKind.REGION_OPENED, 0),
          ev(ANNA, EN_ITEM, PracticeKind.COMPANION_TURN, 3),
          ev(ANNA, EN_ITEM, PracticeKind.SESSION_SUMMARIZED, 10, completed=True)]

    log_content = "\n".join([
        "2026-10-20 08:00:00 - app - INFO - llm_usage corrupted_line_1",
        "2026-10-20 08:01:00 - app - INFO - llm_usage corrupted_line_2",
        "",
    ])
    log_path = tmp_path / "corrupted_only.log"
    log_path.write_text(log_content, encoding="utf-8")

    usage_batch = read_usage([log_path])
    assert len(usage_batch) == 0
    assert usage_batch.malformed_lines == 2

    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report(s0, videos=VIDEOS, salt="s", usage=usage_batch, prices=prices)
    cost_info = report["cost_usd"]

    assert cost_info["malformed_llm_usage_lines"] == 2
    assert cost_info["sessions_priced"] == 0
    assert cost_info["sessions_unpriced"] == 1
    assert cost_info["sessions_missing_usage"] == 1
    assert cost_info["session_target_met"] is None


def test_corrupted_timestamp_on_session_call_is_counted_as_unassigned_and_blocks_target_met(tmp_path):
    """Codex P2 case 1: corrupted timestamp prevents assigning call to session;
    it must be counted separately and block concluding target met when it could affect session metrics."""
    s0 = full_session(ANNA, EN_ITEM, 0)

    log_content = "\n".join([
        # 1 valid companion call for session 0 (0.01 USD)
        f"2026-10-20 08:03:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        f"prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:03:00Z",
        # 1 companion call for the same video with corrupted tokens AND corrupted timestamp
        f"2026-10-20 08:05:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        f"prompt_tokens=-10 completion_tokens=50 reasoning_tokens=None scope=companion:{EN_ITEM} at=corrupted_timestamp",
        "",
    ])
    log_path = tmp_path / "corrupted_ts.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    assert len(batch) == 2
    assert batch[1].at is None
    assert "at" in batch[1].invalid_tokens
    assert "prompt_tokens" in batch[1].invalid_tokens

    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report(s0, videos=VIDEOS, salt="s", usage=batch, prices=prices)
    cost_info = report["cost_usd"]

    # Session 0 itself had line 1 assigned to it and was priced at 0.01
    assert cost_info["sessions_priced"] == 1
    assert cost_info["session_mean"] == 0.01
    assert cost_info["session_p95"] == 0.01

    # Unassigned call is tracked separately
    assert cost_info["unassigned_session_calls"] == 1
    assert cost_info["unassigned_session_calls_missing_time"] == 1
    assert cost_info["unassigned_session_calls_missing_scope"] == 0

    # Target conclusion CANNOT be True because the unassigned session call could affect session metrics!
    assert cost_info["session_target_met"] is None


def test_unassigned_session_call_with_missing_scope_blocks_target_met(tmp_path):
    """Session call with missing scope ID is unassignable and blocks target met."""
    s0 = full_session(ANNA, EN_ITEM, 0)

    log_content = "\n".join([
        # Valid companion call for session 0
        f"2026-10-20 08:03:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        f"prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:03:00Z",
        # Companion call without scope ID (scope=companion)
        "2026-10-20 08:05:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        "prompt_tokens=500000 completion_tokens=0 reasoning_tokens=None scope=companion at=2026-10-20T08:05:00Z",
        "",
    ])
    log_path = tmp_path / "missing_scope.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    assert len(batch) == 2
    assert batch[1].scope_id is None

    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report(s0, videos=VIDEOS, salt="s", usage=batch, prices=prices)
    cost_info = report["cost_usd"]

    assert cost_info["unassigned_session_calls"] == 1
    assert cost_info["unassigned_session_calls_missing_scope"] == 1
    assert cost_info["session_target_met"] is None


def test_unassigned_call_for_unrelated_video_does_not_block_target_met(tmp_path):
    """Unassigned call for an item with no sessions in this run does not block target met of other items."""
    s0 = full_session(ANNA, EN_ITEM, 0)
    unrelated_item = uuid4()

    log_content = "\n".join([
        # Valid companion call for session 0 (0.01 USD <= 0.03 cap)
        f"2026-10-20 08:03:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        f"prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:03:00Z",
        # Unassigned call for an unrelated video
        f"2026-10-20 08:05:00 - app - INFO - llm_usage provider=openai_compatible model=m response_model=CompanionTurnOutput "
        f"prompt_tokens=500000 completion_tokens=0 reasoning_tokens=None scope=companion:{unrelated_item} at=corrupted_time",
        "",
    ])
    log_path = tmp_path / "unrelated.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    prices = {"m": Price(0.01, 0.0)}
    report = pilot_report(s0, videos=VIDEOS, salt="s", usage=batch, prices=prices)
    cost_info = report["cost_usd"]

    assert cost_info["unassigned_session_calls"] == 1
    assert cost_info["sessions_priced"] == 1
    assert cost_info["session_target_met"] is True


def test_missing_model_in_session_call_with_wildcard_price_is_unpriced(tmp_path):
    """Codex P2 case 2 in session context: missing model cannot be priced by wildcard *."""
    s0 = full_session(ANNA, EN_ITEM, 0)

    log_content = "\n".join([
        # Companion call missing model=... but with wildcard price provided
        f"2026-10-20 08:03:00 - app - INFO - llm_usage provider=openai_compatible response_model=CompanionTurnOutput "
        f"prompt_tokens=1000000 completion_tokens=0 reasoning_tokens=None scope=companion:{EN_ITEM} at=2026-10-20T08:03:00Z",
        "",
    ])
    log_path = tmp_path / "no_model.log"
    log_path.write_text(log_content, encoding="utf-8")

    batch = read_usage([log_path])
    assert len(batch) == 1
    assert batch[0].model == "unknown"

    prices = {"*": Price(0.01, 0.0)}
    report = pilot_report(s0, videos=VIDEOS, salt="s", usage=batch, prices=prices)
    cost_info = report["cost_usd"]

    assert cost_info["sessions_priced"] == 0
    assert cost_info["sessions_unpriced"] == 1
    assert cost_info["sessions_missing_price"] == 1
    assert cost_info["sessions_invalid_tokens"] == 1
    assert cost_info["session_target_met"] is None

