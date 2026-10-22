"""Ledger cost report: pure rules on fake rows (no database). See scripts/learning/ledger_cost_report.py."""
import csv
import io
import json
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from scripts.learning import ledger_cost_report as report

KEY = uuid4()
OTHER = uuid4()
ACTUAL, RESERVED = 0.00062, 0.0028
DAY = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)


def row(basis, *, requested=DAY, work=KEY, model="it-flash-lite", version="v1", kind="region_preparation",
        reserved=RESERVED, actual=None, charged=None, late=None, violation=False):
    if charged is None:
        charged = {"settled": actual if actual is not None else reserved,  # unknown settle: the full reservation
                   "overdue_reserved": reserved, "expired": reserved, "open": 0.0, "released": 0.0}[basis]
    return {"id": uuid4(), "kind": kind, "work_key": work, "scope_id": None, "model": model, "price_version": version,
            "requested_at": requested, "expires_at": requested + timedelta(minutes=10), "charge_basis": basis,
            "reserved_usd": reserved, "actual_usd": actual, "late_actual_usd": late,
            "bound_violation": violation, "charged_usd": charged}


def one(rows, **kwargs):
    report_ = report.ledger_report(rows, **kwargs)
    return report_["totals"], report_["rows"]


# --- each charge basis lands in exactly one bucket -----------------------------------------------------------------

def test_a_settled_call_with_an_actual_cost_is_known_and_the_group_is_complete():
    totals, rows = one([row("settled", actual=ACTUAL)])
    assert rows[0]["status"] == "complete" and rows[0]["reasons"] == ""
    assert totals["actual_known_usd"] == pytest.approx(ACTUAL) and totals["total_actual_usd"] == pytest.approx(ACTUAL)
    assert totals["conservative_usd"] == 0 and totals["charged_usd"] == pytest.approx(ACTUAL)


def test_a_settled_call_without_an_actual_cost_is_conservative_never_zero():
    totals, rows = one([row("settled", actual=None)])
    assert totals["settled_unknown_calls"] == 1
    assert totals["conservative_usd"] == pytest.approx(RESERVED) and totals["actual_known_usd"] == 0
    assert totals["total_actual_usd"] is None  # an unknown cost never becomes a total
    assert totals["status"] == "partial" and "settled_without_actual" in totals["reasons"]


def test_an_overdue_reservation_is_charged_in_full_without_any_sweep():
    past = DAY - timedelta(hours=2)
    totals, rows = one([row("overdue_reserved", requested=past)])
    assert totals["overdue_calls"] == 1 and totals["conservative_usd"] == pytest.approx(RESERVED)
    assert totals["total_actual_usd"] is None and "overdue_unsettled" in totals["reasons"]


def test_an_expired_call_keeps_a_late_settle_for_information_and_adds_it_to_nothing():
    totals, rows = one([row("expired", late=0.0005)])
    assert totals["expired_calls"] == 1
    assert totals["conservative_usd"] == pytest.approx(RESERVED)  # the charge stays the reservation
    assert totals["late_actual_usd"] == pytest.approx(0.0005)
    assert totals["actual_known_usd"] == 0 and totals["charged_usd"] == pytest.approx(RESERVED)  # never counted twice
    assert totals["total_actual_usd"] is None and "expired_unsettled" in totals["reasons"]


def test_an_open_reservation_shows_its_amount_and_charges_nothing_yet():
    totals, rows = one([row("open", reserved=0.0028)])
    assert totals["open_calls"] == 1 and totals["open_reserved_usd"] == pytest.approx(0.0028)
    assert totals["charged_usd"] == 0 and totals["conservative_usd"] == 0
    assert totals["status"] == "partial" and "open_reservations" in totals["reasons"]


def test_a_released_call_was_never_sent_so_it_costs_nothing_and_keeps_the_group_complete():
    totals, rows = one([row("released", charged=0.0)])
    assert totals["released_calls"] == 1 and totals["charged_usd"] == 0
    assert totals["status"] == "complete" and totals["total_actual_usd"] == 0


def test_a_settled_bound_violation_is_counted_once_at_its_actual_cost_and_stays_complete():
    totals, rows = one([row("settled", actual=0.0226, violation=True)])
    assert totals["bound_violations"] == 1 and totals["actual_known_usd"] == pytest.approx(0.0226)
    assert totals["charged_usd"] == pytest.approx(0.0226)  # not charged again on top of the reservation
    assert totals["status"] == "complete"


def test_a_late_bound_violation_on_an_expired_call_makes_the_group_partial():
    totals, rows = one([row("expired", late=0.0226, violation=True)])
    assert totals["bound_violations"] == 1 and totals["late_actual_usd"] == pytest.approx(0.0226)
    assert totals["charged_usd"] == pytest.approx(RESERVED)  # the real overrun was never charged
    assert "late_bound_violation" in totals["reasons"] and totals["total_actual_usd"] is None


def test_a_row_whose_charge_does_not_add_up_is_partial_not_hidden():
    totals, rows = one([row("settled", actual=ACTUAL, charged=0.5)])
    assert totals["inconsistent_rows"] == 1 and totals["status"] == "partial"
    assert "charge_does_not_add_up" in totals["reasons"] and totals["total_actual_usd"] is None


def test_a_call_without_a_work_key_is_counted_and_makes_the_group_partial():
    totals, rows = one([row("settled", actual=ACTUAL, work=None)])
    assert totals["unattributed_calls"] == 1 and rows[0]["work_key"] is None
    assert "unattributed_calls" in totals["reasons"] and totals["total_actual_usd"] is None


def test_an_unknown_charge_basis_is_refused():
    with pytest.raises(ValueError):
        one([row("settled", actual=ACTUAL) | {"charge_basis": "guessed"}])


# --- UTC day boundary, windows, time zones -------------------------------------------------------------------------

def test_the_day_is_the_utc_day_so_23_59_59_and_midnight_land_on_different_days():
    last = datetime(2026, 10, 21, 23, 59, 59, 999000, tzinfo=UTC)
    first = datetime(2026, 10, 22, 0, 0, 0, tzinfo=UTC)
    _, rows = one([row("settled", actual=ACTUAL, requested=last), row("settled", actual=ACTUAL, requested=first)])
    assert [item["day"] for item in rows] == ["2026-10-21", "2026-10-22"]


def test_a_local_time_is_converted_to_utc_before_the_day_is_taken():
    # 06:30 on 22 October at +07:00 is 23:30 UTC on 21 October.
    local = datetime(2026, 10, 22, 6, 30, tzinfo=timezone(timedelta(hours=7)))
    _, rows = one([row("settled", actual=ACTUAL, requested=local)])
    assert rows[0]["day"] == "2026-10-21"


def test_the_window_is_inclusive_on_both_ends_in_utc_days():
    rows_in = [row("settled", actual=ACTUAL, requested=datetime(2026, 10, d, 9, tzinfo=UTC)) for d in (20, 21, 22, 23)]
    totals, rows = one(rows_in, date_from=date(2026, 10, 21), date_to=date(2026, 10, 22))
    assert [item["day"] for item in rows] == ["2026-10-21", "2026-10-22"]
    assert totals["calls"] == 2


def test_a_naive_timestamp_is_refused_rather_than_guessed():
    with pytest.raises(ValueError):
        one([row("settled", actual=ACTUAL, requested=datetime(2026, 10, 21, 12))])


# --- grouping and totals ----------------------------------------------------------------------------------------------

def test_groups_split_by_model_price_version_kind_and_work_key_and_totals_sum_them():
    rows = [
        row("settled", actual=0.001, work=KEY),
        row("settled", actual=0.002, work=OTHER),
        row("settled", actual=0.004, work=KEY, model="other-model"),
        row("settled", actual=0.008, work=KEY, version="v2"),
        row("settled", actual=0.016, work=KEY, kind="video_preparation"),
    ]
    totals, groups = one(rows)
    assert len(groups) == 5
    assert totals["actual_known_usd"] == pytest.approx(0.031)
    assert sum(item["actual_known_usd"] for item in groups) == pytest.approx(totals["actual_known_usd"])


def test_one_incomplete_group_does_not_make_a_complete_group_partial():
    totals, groups = one([row("settled", actual=ACTUAL, work=KEY), row("open", work=OTHER)])
    by_key = {item["work_key"]: item["status"] for item in groups}
    assert by_key == {str(KEY): "complete", str(OTHER): "partial"}
    assert totals["status"] == "partial"


def test_amounts_must_be_finite_numbers():
    with pytest.raises(ValueError):
        one([row("settled", actual=float("nan"))])


def test_the_report_is_deterministic_in_its_ordering():
    rows = [row("settled", actual=0.001, requested=DAY + timedelta(hours=h)) for h in (5, 1, 3)]
    _, first = one(rows)
    _, second = one(list(reversed(rows)))
    assert first == second


# --- CSV and JSON --------------------------------------------------------------------------------------------------

def test_csv_writes_unknown_cells_empty_and_keeps_every_column():
    report_ = report.ledger_report([row("settled", actual=None, work=None)])
    handle = io.StringIO()
    report.write_csv(report_["rows"], handle)
    records = list(csv.DictReader(io.StringIO(handle.getvalue())))
    assert list(records[0].keys()) == list(report.CSV_FIELDS)
    assert records[0]["work_key"] == "" and records[0]["total_actual_usd"] == ""
    assert records[0]["status"] == "partial"


def test_json_rows_load_iso_timestamps_and_plain_numbers(tmp_path: Path):
    payload = [{"requested_at": "2026-10-21T23:59:59.999000+00:00", "expires_at": "2026-10-22T00:09:59Z",
                "model": "it-flash-lite", "price_version": "v1", "kind": "region_preparation", "work_key": str(KEY),
                "charge_basis": "settled", "reserved_usd": 0.0028, "actual_usd": 0.00062, "late_actual_usd": None,
                "bound_violation": False, "charged_usd": 0.00062}]
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = report.load_rows_json(path)
    totals, _ = one(loaded)
    assert totals["actual_known_usd"] == pytest.approx(0.00062)
    assert loaded[0]["requested_at"].tzinfo is not None


def test_decimal_values_from_the_database_are_read_as_floats():
    totals, _ = one([row("settled", actual=Decimal("0.00062"), charged=Decimal("0.00062"))])
    assert totals["actual_known_usd"] == pytest.approx(0.00062)


def test_the_command_line_writes_json_and_csv_from_exported_rows(tmp_path: Path, capsys):
    rows = [{"requested_at": "2026-10-21T10:00:00+00:00", "expires_at": "2026-10-21T10:10:00+00:00",
             "model": "it-flash-lite", "price_version": "v1", "kind": "video_preparation", "work_key": str(KEY),
             "charge_basis": "settled", "reserved_usd": 0.0028, "actual_usd": 0.00062, "late_actual_usd": None,
             "bound_violation": False, "charged_usd": 0.00062}]
    source = tmp_path / "rows.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    out_json, out_csv = tmp_path / "report.json", tmp_path / "report.csv"
    code = report.main(["--rows-json", str(source), "--from", "2026-10-21", "--to", "2026-10-21",
                        "--json", str(out_json), "--csv", str(out_csv)])
    assert code == 0
    written = json.loads(out_json.read_text(encoding="utf-8"))
    assert written["source"] == "v3.ai_cost_call_charges" and written["totals"]["status"] == "complete"
    assert written["window_utc"] == {"from": "2026-10-21", "to": "2026-10-21"}
    assert "real cost" in written["definitions"]["actual_known_usd"]
    records = list(csv.DictReader(out_csv.open(encoding="utf-8")))
    assert records[0]["total_actual_usd"] == "0.00062"
    assert "malformed" not in capsys.readouterr().err


def test_the_command_line_refuses_an_empty_window_and_a_missing_dsn(tmp_path: Path):
    with pytest.raises(SystemExit):
        report.main(["--rows-json", str(tmp_path / "x.json"), "--from", "2026-10-22", "--to", "2026-10-21"])
    with pytest.raises(SystemExit):
        report.main(["--dsn-env", "DEEPLINGO_LEDGER_DSN_NOT_SET_IN_TESTS"])


# --- no data is never a confirmed zero; a missing amount is refused, not zero ---------------------------------------

def test_an_empty_ledger_has_no_total_and_says_why():
    totals, rows = one([])
    assert rows == [] and totals["total_actual_usd"] is None
    assert totals["status"] == "partial" and totals["reasons"] == "no_ledger_rows"


def test_a_window_without_rows_does_not_report_a_zero_total():
    totals, rows = one([row("settled", actual=ACTUAL, requested=DAY)], date_from=date(2026, 11, 1), date_to=date(2026, 11, 2))
    assert totals["calls"] == 0 and totals["total_actual_usd"] is None and totals["reasons"] == "no_ledger_rows"


def test_released_calls_are_a_real_zero_and_stay_complete():
    totals, rows = one([row("released", charged=0.0)])
    assert totals["calls"] == 1 and totals["total_actual_usd"] == 0 and totals["reasons"] == ""


def test_a_missing_charge_is_refused_not_counted_as_zero():
    bad = row("settled", actual=ACTUAL) | {"charged_usd": None}
    with pytest.raises(ValueError, match="charged_usd"):
        one([bad])


def test_a_missing_reservation_on_an_open_call_is_refused_not_counted_as_zero():
    bad = row("open") | {"reserved_usd": None}
    with pytest.raises(ValueError, match="reserved_usd"):
        one([bad])


def test_an_unknown_actual_and_an_unknown_late_cost_are_allowed_because_they_are_real_unknowns():
    totals, rows = one([row("settled", actual=None), row("expired", late=None)])
    assert totals["settled_unknown_calls"] == 1 and totals["expired_calls"] == 1
    assert totals["total_actual_usd"] is None  # unknown, shown as unknown
