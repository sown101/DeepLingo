"""Ledger cost report on a real local PostgreSQL: the rows come from the ledger RPCs (as the application role) and the
report reads `v3.ai_cost_call_charges` through its read-only session. Every total is checked against a SQL sum on the
view. Skipped unless DEEPLINGO_IT_PG_RUNTIME is set, like the rest of this package.
"""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.integration.test_budget_pipeline_pg import (  # noqa: F401 - fixtures and the environment gate
    RUNTIME,
    app_db,
    owner,
    pg_chain,
    registry,
)

pytestmark = pytest.mark.skipif(not RUNTIME, reason="set DEEPLINGO_IT_PG_RUNTIME to a disposable local PostgreSQL")

if RUNTIME:
    import psycopg2

    from scripts.learning import ledger_cost_report as report
    from tests.integration.test_budget_pipeline_pg import _owner

MODEL, VERSION = "it-flash-lite", "it-2026-10-22"
RESERVED = 0.0028
ACTUAL = 0.00062
WIDE = (datetime(2000, 1, 1).date(), datetime(2100, 1, 1).date())


def _reserve(app_db, work, *, amount=RESERVED, ttl=600):
    call = uuid4()
    with app_db.cursor() as cur:
        cur.execute("select v3.reserve_ai_budget(%s::uuid, null::uuid, 'region_preparation', 'gemini', %s, %s, "
                    "%s::numeric, %s::integer, %s::uuid)", (str(call), MODEL, VERSION, amount, ttl, str(work)))
    return call


def _settle(app_db, call, actual, *, status=200):
    with app_db.cursor() as cur:
        cur.execute("select v3.settle_ai_budget(%s::uuid, %s::numeric, %s::integer, 400, 100, 600)",
                    (str(call), actual, status))


def _make_overdue(owner, call, *, minutes=5):
    with owner.cursor() as cur:  # the reservation's lifetime passing; no sweep is run
        cur.execute("update v3.ai_cost_calls set expires_at = now() - make_interval(mins => %s) where id = %s",
                    (minutes, str(call)))


def _set_requested(owner, call, when):
    with owner.cursor() as cur:
        cur.execute("update v3.ai_cost_calls set requested_at = %s where id = %s", (when, str(call)))


def _view_sums(owner, keys) -> dict:
    with owner.cursor() as cur:
        cur.execute("select count(*), coalesce(sum(charged_usd), 0), coalesce(sum(case when charge_basis = 'settled' "
                    "then actual_usd end), 0) from v3.ai_cost_call_charges where work_key = any(%s::uuid[])",
                    ([str(key) for key in keys],))
        calls, charged, actual = cur.fetchone()
    return {"calls": calls, "charged": float(charged), "actual": float(actual)}


def _report(keys, **kwargs):
    """The report over its own read-only connection to the same database, restricted to this test's work keys."""
    reader = _owner(None)
    try:
        rows = report.fetch_rows(reader, *WIDE)
    finally:
        reader.close()
    mine = set(str(key) for key in keys)
    return report.ledger_report([row for row in rows if row["work_key"] in mine], **kwargs)


def test_settled_calls_per_utc_day_and_key_match_the_view(app_db, owner, registry):
    today = datetime(2026, 10, 21, 23, 59, 59, 999000, tzinfo=UTC)
    tomorrow = datetime(2026, 10, 22, 0, 0, 0, tzinfo=UTC)
    work_a, work_b = uuid4(), uuid4()
    registry.keys.update({work_a, work_b})
    first, second = _reserve(app_db, work_a), _reserve(app_db, work_b)
    _settle(app_db, first, ACTUAL)
    _settle(app_db, second, ACTUAL)
    _set_requested(owner, first, today)
    _set_requested(owner, second, tomorrow)
    rep = _report([work_a, work_b], date_from=datetime(2026, 10, 21).date(),
                  date_to=datetime(2026, 10, 22).date())
    assert [row["day"] for row in rep["rows"]] == ["2026-10-21", "2026-10-22"]
    assert rep["totals"]["status"] == "complete" and rep["totals"]["calls"] == 2
    sums = _view_sums(owner, [work_a, work_b])
    assert rep["totals"]["charged_usd"] == pytest.approx(sums["charged"])
    assert rep["totals"]["actual_known_usd"] == pytest.approx(sums["actual"])
    assert rep["totals"]["total_actual_usd"] == pytest.approx(2 * ACTUAL)


def test_an_unswept_overdue_reservation_is_charged_in_full_and_reported_as_such(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    call = _reserve(app_db, work, ttl=1)
    _make_overdue(owner, call)
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    totals = rep["totals"]
    assert totals["overdue_calls"] == 1 and totals["open_calls"] == 0
    assert totals["conservative_usd"] == pytest.approx(RESERVED) and totals["charged_usd"] == pytest.approx(RESERVED)
    assert totals["total_actual_usd"] is None and "overdue_unsettled" in totals["reasons"]
    assert _view_sums(owner, [work])["charged"] == pytest.approx(totals["charged_usd"])


def test_a_late_settle_is_kept_for_information_and_never_added_to_the_charge(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    call = _reserve(app_db, work, ttl=1)
    _make_overdue(owner, call)
    _settle(app_db, call, 0.0005)  # the settle arrives after expiry: the call becomes expired, late cost recorded
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    totals = rep["totals"]
    assert totals["expired_calls"] == 1 and totals["late_actual_usd"] == pytest.approx(0.0005)
    assert totals["charged_usd"] == pytest.approx(RESERVED)  # the reservation, once
    assert totals["actual_known_usd"] == 0 and totals["bound_violations"] == 0
    assert _view_sums(owner, [work])["charged"] == pytest.approx(totals["charged_usd"])


def test_a_late_overrun_is_flagged_and_its_cost_is_not_charged_on_top(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    call = _reserve(app_db, work, ttl=1)
    _make_overdue(owner, call)
    _settle(app_db, call, 0.0226)  # above the reservation, after expiry
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    totals = rep["totals"]
    assert totals["bound_violations"] == 1 and "late_bound_violation" in totals["reasons"]
    assert totals["charged_usd"] == pytest.approx(RESERVED) and totals["late_actual_usd"] == pytest.approx(0.0226)
    assert totals["total_actual_usd"] is None


def test_a_settled_call_without_an_actual_cost_is_conservative_not_zero(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    call = _reserve(app_db, work)
    _settle(app_db, call, None)  # the provider's usage was unreadable
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    totals = rep["totals"]
    assert totals["settled_unknown_calls"] == 1 and totals["actual_known_usd"] == 0
    assert totals["conservative_usd"] == pytest.approx(RESERVED) and totals["total_actual_usd"] is None
    assert "settled_without_actual" in totals["reasons"]


def test_an_open_reservation_shows_its_amount_and_keeps_the_group_partial(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    _reserve(app_db, work)  # neither settled nor overdue yet
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    totals = rep["totals"]
    assert totals["open_calls"] == 1 and totals["open_reserved_usd"] == pytest.approx(RESERVED)
    assert totals["charged_usd"] == 0 and totals["status"] == "partial" and "open_reservations" in totals["reasons"]


def test_a_released_call_costs_nothing_and_the_report_says_so(app_db, owner, registry):
    work = uuid4()
    registry.keys.add(work)
    call = _reserve(app_db, work)
    with app_db.cursor() as cur:
        cur.execute("select v3.release_ai_budget(%s::uuid)", (str(call),))
    rep = _report([work], date_from=WIDE[0], date_to=WIDE[1])
    assert rep["totals"]["released_calls"] == 1 and rep["totals"]["charged_usd"] == 0
    assert rep["totals"]["status"] == "complete" and rep["totals"]["total_actual_usd"] == 0


def test_the_per_work_breakdown_isolates_a_video_or_region_from_another(app_db, owner, registry):
    region, video = uuid4(), uuid4()
    registry.keys.update({region, video})
    _settle(app_db, _reserve(app_db, region), ACTUAL)
    _settle(app_db, _reserve(app_db, video), 0.0009)
    rep = _report([region, video], date_from=WIDE[0], date_to=WIDE[1])
    per_key = {row["work_key"]: row for row in rep["rows"]}
    assert per_key[str(region)]["actual_known_usd"] == pytest.approx(ACTUAL)
    assert per_key[str(video)]["actual_known_usd"] == pytest.approx(0.0009)
    assert rep["totals"]["actual_known_usd"] == pytest.approx(ACTUAL + 0.0009)


def test_the_reader_cannot_write(owner):
    """The reader's session is read-only: the SELECT succeeds, and a write is refused with SQLSTATE 25006."""
    reader = _owner(None)
    try:
        rows = report.fetch_rows(reader, *WIDE)  # outside any raises block: a failure here is a real failure
        assert isinstance(rows, list)
        with pytest.raises(psycopg2.Error) as info:
            with reader.cursor() as cur:
                cur.execute("insert into v3.ai_budget_scopes (kind, scope_key, cap_usd) "
                            "values ('region_preparation', gen_random_uuid(), 0.1)")
        assert info.value.pgcode == "25006"  # read_only_sql_transaction
    finally:
        reader.close()
