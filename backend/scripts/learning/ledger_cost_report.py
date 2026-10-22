"""Cost report from the AI cost ledger (M2.3a/b), read from `v3.ai_cost_call_charges`. Read-only.

Companion to the log report (`llm_cost_report.py`, which stays as it is): the log report prices calls from
`llm_usage` lines; this one reports what the ledger recorded, per UTC day, model, price version, work kind and
work key (the region or video). It does not share functions with the log report because the ledger has no token
counts; it follows the same rules: a cost that is not known is never written as 0.

Every ledger call falls into exactly one charge basis (the view's `charge_basis`):

- settled with actual cost        -> `actual_known_usd`: the real cost, charged once.
- settled without actual cost     -> `conservative_usd`: unknown cost, charged as the full reservation.
- overdue_reserved                -> `conservative_usd`: never settled and past its expiry, charged in full, whether
                                     or not a sweep has run. The sweep is not needed for the report.
- expired                         -> `conservative_usd`: charged in full. A late settle is kept in `late_actual_usd`
                                     for information only: it is NOT added to any total, so nothing is counted twice.
- open                            -> `open_reserved_usd`: reserved and not yet expired. Nothing is charged yet; the
                                     amount is shown so an open budget is visible, and it makes the group partial.
- released                        -> nothing: the request was never sent.

`charged_usd` is the table's charge. It always equals `actual_known_usd + conservative_usd`; a row where it does not
is counted as `inconsistent_rows` and the group is partial. `total_actual_usd` is written only when the group is
`complete`: no open, overdue, expired, unknown-cost, unattributed or inconsistent rows, and no late bound violation.
A `bound_violation` on a settled call is a cost above its reservation that IS in `actual_known_usd`, so it is counted
but does not make the total partial; on an expired call the real cost is not charged, so it makes the group partial.

Usage:
    venv/Scripts/python -m scripts.learning.ledger_cost_report --rows-json rows.json --json report.json --csv report.csv
    (WSL, with psycopg2 and DEEPLINGO_LEDGER_PG_DSN set)
    python3 -m scripts.learning.ledger_cost_report --dsn-env DEEPLINGO_LEDGER_PG_DSN --from 2026-10-01 --to 2026-10-31 --json r.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, TextIO

SOURCE = "v3.ai_cost_call_charges"
BASES = frozenset({"settled", "overdue_reserved", "expired", "open", "released"})
ROUND = 8
CSV_FIELDS = (
    "day", "model", "price_version", "kind", "work_key", "calls", "settled_actual_calls", "settled_unknown_calls",
    "expired_calls", "overdue_calls", "open_calls", "released_calls", "actual_known_usd", "conservative_usd",
    "charged_usd", "open_reserved_usd", "late_actual_usd", "bound_violations", "unattributed_calls",
    "inconsistent_rows", "total_actual_usd", "status", "reasons",
)
FETCH_SQL = """
    select id, kind, work_key, scope_id, provider, model, price_version, requested_at, expires_at, charge_basis,
           reserved_usd, actual_usd, late_actual_usd, bound_violation, charged_usd
    from v3.ai_cost_call_charges
    where requested_at >= %(start)s and requested_at < %(end)s
    order by requested_at, id
"""
DEFINITIONS = {
    "actual_known_usd": "real cost of settled calls, charged once",
    "conservative_usd": "charged in full without a known real cost: unknown settle, overdue, or expired",
    "open_reserved_usd": "reserved and not yet expired; not charged yet",
    "late_actual_usd": "informational only: cost reported after expiry; never added to a total",
    "total_actual_usd": "written only when status is complete",
}


def _usd(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value) if isinstance(value, (Decimal, int, float)) and not isinstance(value, bool) else math.nan
    if not math.isfinite(number):
        raise ValueError("ledger amounts must be finite numbers or null")
    return number


def _required(value: Any, name: str) -> float:
    """An amount the ledger always writes. A missing one means the input is not a ledger row: refused, not zero."""
    number = _usd(value)
    if number is None:
        raise ValueError(f"ledger row is missing {name}; a missing amount is never reported as 0")
    return number


def _utc_day(value: Any) -> date:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("requested_at must be a timezone-aware datetime")
    return value.astimezone(UTC).date()


class _Bucket:
    def __init__(self) -> None:
        self.calls = self.settled_actual = self.settled_unknown = self.expired = 0
        self.overdue = self.open = self.released = 0
        self.actual_known = self.conservative = self.charged = self.open_reserved = self.late = 0.0
        self.bound_violations = self.late_violations = self.unattributed = self.inconsistent = 0

    def add(self, row: dict) -> None:
        basis = row["charge_basis"]
        if basis not in BASES:
            raise ValueError(f"unknown charge basis {basis!r}")
        charged = _required(row.get("charged_usd"), "charged_usd")  # a missing charge is refused, never 0
        actual = _usd(row.get("actual_usd"))
        late = _usd(row.get("late_actual_usd"))
        self.calls += 1
        self.charged += charged
        if row.get("work_key") is None:
            self.unattributed += 1
        if row.get("bound_violation"):
            self.bound_violations += 1
        if basis == "settled":
            if actual is None:
                self.settled_unknown += 1
                self.conservative += charged
            else:
                self.settled_actual += 1
                self.actual_known += actual
                if abs(charged - actual) > 1e-9:
                    self.inconsistent += 1
        elif basis == "overdue_reserved":
            self.overdue += 1
            self.conservative += charged
        elif basis == "expired":
            self.expired += 1
            self.conservative += charged
            self.late += late or 0.0
            if row.get("bound_violation") and late is not None:
                self.late_violations += 1
        elif basis == "open":
            self.open += 1
            self.open_reserved += _required(row.get("reserved_usd"), "reserved_usd")
            if charged:
                self.inconsistent += 1
        else:  # released: the request was never sent, nothing is charged
            self.released += 1
            if charged:
                self.inconsistent += 1
        if basis != "settled" and actual is not None:
            self.inconsistent += 1  # an actual cost is only ever written by a settle

    def reasons(self) -> list[str]:
        reasons = []
        for name, count in (
            ("open_reservations", self.open), ("overdue_unsettled", self.overdue),
            ("expired_unsettled", self.expired), ("settled_without_actual", self.settled_unknown),
            ("late_bound_violation", self.late_violations), ("unattributed_calls", self.unattributed),
            ("inconsistent_rows", self.inconsistent),
        ):
            if count:
                reasons.append(name)
        if abs(self.charged - (self.actual_known + self.conservative)) > 1e-6:
            reasons.append("charge_does_not_add_up")
        return reasons

    def as_counts(self) -> dict:
        reasons = self.reasons()
        if self.calls == 0:
            reasons = ["no_ledger_rows"]  # no rows is not a confirmed zero cost
        complete = not reasons
        return {
            "calls": self.calls, "settled_actual_calls": self.settled_actual,
            "settled_unknown_calls": self.settled_unknown, "expired_calls": self.expired,
            "overdue_calls": self.overdue, "open_calls": self.open, "released_calls": self.released,
            "actual_known_usd": round(self.actual_known, ROUND),
            "conservative_usd": round(self.conservative, ROUND),
            "charged_usd": round(self.charged, ROUND),
            "open_reserved_usd": round(self.open_reserved, ROUND),
            "late_actual_usd": round(self.late, ROUND),
            "bound_violations": self.bound_violations, "unattributed_calls": self.unattributed,
            "inconsistent_rows": self.inconsistent,
            "total_actual_usd": round(self.actual_known, ROUND) if complete else None,
            "status": "complete" if complete else "partial",
            "reasons": ";".join(reasons),
        }


def _sort_key(key: tuple) -> tuple:
    day, model, version, kind, work = key
    return (day, model, version, kind, "" if work is None else work)


def ledger_report(rows: Iterable[dict], *, date_from: date | None = None, date_to: date | None = None,
                  generated_at: str | None = None) -> dict:
    """Pure: grouped rows and totals from ledger rows as the view returns them. `date_to` is inclusive."""
    groups: dict[tuple, _Bucket] = defaultdict(_Bucket)
    total = _Bucket()
    for row in rows:
        day = _utc_day(row["requested_at"])
        if date_from is not None and day < date_from or date_to is not None and day > date_to:
            continue
        key = (day.isoformat(), row["model"], row["price_version"], row["kind"],
               None if row.get("work_key") is None else str(row["work_key"]))
        groups[key].add(row)
        total.add(row)
    report_rows = []
    for key in sorted(groups, key=_sort_key):
        day, model, version, kind, work = key
        report_rows.append({"day": day, "model": model, "price_version": version, "kind": kind,
                            "work_key": work, **groups[key].as_counts()})
    return {
        "generated_at": generated_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": SOURCE,
        "window_utc": {"from": date_from.isoformat() if date_from else None,
                       "to": date_to.isoformat() if date_to else None},
        "definitions": DEFINITIONS,
        "totals": total.as_counts(),
        "rows": report_rows,
    }


def write_csv(rows: list[dict], handle: TextIO) -> None:
    """Null cells (cost not known, no key) are written empty; the status column says why."""
    writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: "" if row[field] is None else row[field] for field in CSV_FIELDS})


def _window_bounds(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    start = datetime(date_from.year, date_from.month, date_from.day, tzinfo=UTC) if date_from else None
    end = (datetime(date_to.year, date_to.month, date_to.day, tzinfo=UTC) + timedelta(days=1)) if date_to else None
    return start, end


def fetch_rows(conn, date_from: date | None = None, date_to: date | None = None) -> list[dict]:
    """Read-only: one SELECT on the view inside a read-only transaction."""
    start, end = _window_bounds(date_from, date_to)
    conn.set_session(readonly=True)  # the session refuses writes; the report only reads
    with conn.cursor() as cur:
        cur.execute(FETCH_SQL, {"start": start or datetime.min.replace(tzinfo=UTC),
                                "end": end or datetime.max.replace(tzinfo=UTC)})
        names = [column[0] for column in cur.description]
        return [dict(zip(names, values)) for values in cur.fetchall()]


def load_rows_json(path: Path) -> list[dict]:
    """Rows exported earlier (or written by a test): ISO timestamps, numbers or null for amounts."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("rows file must be a JSON list")
    rows = []
    for item in raw:
        row = dict(item)
        for name in ("requested_at", "expires_at"):
            if isinstance(row.get(name), str):
                row[name] = datetime.fromisoformat(row[name].replace("Z", "+00:00"))
        rows.append(row)
    return rows


def _parse_day(text: str) -> date:
    return date.fromisoformat(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dsn-env", help="name of the environment variable holding the read-only DSN (never printed)")
    source.add_argument("--rows-json", type=Path, help="ledger rows exported as JSON instead of a database")
    parser.add_argument("--from", dest="date_from", type=_parse_day, help="first UTC day, inclusive (YYYY-MM-DD)")
    parser.add_argument("--to", dest="date_to", type=_parse_day, help="last UTC day, inclusive (YYYY-MM-DD)")
    parser.add_argument("--json", type=Path, help="write the JSON report here")
    parser.add_argument("--csv", type=Path, help="write the grouped rows as CSV here")
    args = parser.parse_args(argv)
    if args.date_from and args.date_to and args.date_from > args.date_to:
        parser.error("--from is after --to")

    if args.rows_json:
        rows = load_rows_json(args.rows_json)
    else:
        dsn = os.environ.get(args.dsn_env, "")
        if not dsn:
            parser.error(f"{args.dsn_env} is not set")
        import psycopg2  # noqa: PLC0415 - only the database path needs the driver

        conn = psycopg2.connect(dsn)
        try:
            rows = fetch_rows(conn, args.date_from, args.date_to)
        finally:
            conn.close()
    report = ledger_report(rows, date_from=args.date_from, date_to=args.date_to)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as handle:
            write_csv(report["rows"], handle)
    if not args.json and not args.csv:
        print(text)
    totals = report["totals"]
    print(f"{totals['calls']} calls, status={totals['status']}, total_actual_usd={totals['total_actual_usd']}, "
          f"charged_usd={totals['charged_usd']}, reasons={totals['reasons'] or '-'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
