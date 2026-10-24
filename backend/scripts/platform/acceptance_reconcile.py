"""Reconciliation of one acceptance run: the run's journal against the ledger rows of its one scope. Pure logic.

The journal is the run's own evidence (app/platform/llm/acceptance.py `record`): `reserved` before any send, `sent` before
the send, `answer` or `send_error` after it, `settle` after the settle call. The ledger rows are the scope's calls.

Classes, as in the enforce accounting: `definite` (the journal and the ledger contradict each other, or money moved with no
recorded cause; status failed, exit 5), `unclear` (a reservation whose outcome is not proven; status
needs_reconciliation, exit 3). Unknown costs stay null in the totals, and an unknown cost is charged as its reservation.
"""
from __future__ import annotations

import math
from collections import defaultdict
from decimal import Decimal
from typing import Any

DEFINITE, UNCLEAR = "definite", "unclear"
EXIT_CODES = {"completed": 0, "needs_reconciliation": 3, "failed": 5}


def _f(value: Any) -> float | None:
    return None if value is None or value == "" else float(value)


def _same(a: float | None, b: float | None, tol: float = 1e-8) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def reconcile(*, run_id: str, cap_usd: float, events: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []

    def issue(cls: str, code: str, detail: str, call_id: str | None = None) -> None:
        issues.append({"class": cls, "code": code, "call_id": call_id, "detail": detail})

    for e in events:
        if e.get("run_id") != run_id:
            issue(DEFINITE, "foreign_event", "a journal line belongs to another run", e.get("call_id"))
    by_call: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        if e.get("call_id"):
            by_call[str(e["call_id"])].append(e)

    rows_by_id = {str(r["id"]): r for r in rows}
    for r in rows:
        if str(r.get("kind")) != "acceptance_run":
            issue(DEFINITE, "row_kind", f"a row in the run's scope has kind {r.get('kind')!r}", str(r["id"]))

    for call_id, chain in by_call.items():
        names = [e["event"] for e in chain]
        if "reserved" not in names:
            issue(DEFINITE, "sent_without_reservation" if "sent" in names else "settle_without_reservation",
                  "a call was journaled without a confirmed reservation", call_id)
            continue
        if "sent" in names and not ({"answer", "send_error"} & set(names)):
            issue(UNCLEAR, "send_outcome_unknown", "a send was journaled and its outcome was not", call_id)
        if "settle" not in names and "reserved" in names:
            issue(UNCLEAR, "settle_not_journaled", "a reservation was made and its settle was not journaled", call_id)
        if call_id not in rows_by_id:
            issue(DEFINITE, "journal_without_row", "the journal confirmed a reservation the ledger does not hold", call_id)

    for call_id, row in rows_by_id.items():
        chain = by_call.get(call_id, [])
        names = [e["event"] for e in chain]
        if "reserved" not in names:
            issue(DEFINITE, "row_without_journal", "a ledger row of the run has no journaled reservation", call_id)
        reserved_event = next((e for e in chain if e["event"] == "reserved"), None)
        if reserved_event is not None and not _same(_f(reserved_event.get("amount_usd")), _f(row.get("reserved_usd"))):
            issue(DEFINITE, "reserved_amount_mismatch", "the reservation in the journal differs from the ledger row", call_id)
        state = row.get("state")
        if state == "settled":
            settles = [e for e in chain if e["event"] == "settle"]
            if not settles:
                issue(DEFINITE, "settled_without_settle", "the ledger row is settled and no settle is journaled", call_id)
            else:
                last = settles[-1]
                if last.get("state") != "settled":
                    issue(DEFINITE, "state_mismatch", "the journal's settle state differs from the ledger row", call_id)
                if not _same(_f(last.get("actual_usd")), _f(row.get("actual_usd"))):
                    issue(DEFINITE, "actual_mismatch", "the actual cost in the journal differs from the ledger row", call_id)
            if not _same(_f(row.get("charged_usd")), _f(row.get("actual_usd"))) and _f(row.get("actual_usd")) is not None:
                issue(DEFINITE, "charge_mismatch", "the charge differs from the actual cost", call_id)
            if row.get("bound_violation"):
                issue(DEFINITE, "overrun", "the cost exceeded the reservation's bound", call_id)
            if row.get("settle_conflict"):
                issue(DEFINITE, "settle_conflict", "a second settle disagreed with the first", call_id)
            if row.get("late_actual_usd") is not None:
                issue(UNCLEAR, "late_actual", "a late actual cost arrived after expiry", call_id)
            if _f(row.get("actual_usd")) is None:
                issue(UNCLEAR, "unknown_cost", "settled with an unknown cost; charged as its reservation", call_id)
        elif state in ("reserved", "expired"):
            issue(UNCLEAR, "open_reservation" if state == "reserved" else "expired_reservation",
                  f"the reservation is {state}; its cost is unknown and is charged as its reservation", call_id)
        elif state == "released":
            if any(e["event"] in ("sent", "answer") for e in chain):
                issue(DEFINITE, "released_after_send", "a released call was sent", call_id)
        else:
            issue(DEFINITE, "unknown_state", f"the row is in state {state!r}", call_id)

    charged = sum(float(r.get("charged_usd") or 0) for r in rows_by_id.values())
    open_reserved = sum(float(r.get("reserved_usd") or 0) for r in rows_by_id.values() if r.get("state") == "reserved")
    total_held = charged + open_reserved
    if total_held > cap_usd + 1e-9:
        issue(DEFINITE, "cap_exceeded", f"the run holds {total_held:.8f} USD, above its cap {cap_usd}")

    known_actual = sum(float(r["actual_usd"]) for r in rows_by_id.values()
                       if r.get("state") == "settled" and r.get("actual_usd") is not None)
    unknown = any(i["code"] in ("unknown_cost", "open_reservation", "expired_reservation") for i in issues)
    definite = [i for i in issues if i["class"] == DEFINITE]
    if definite:
        status = "failed"
    elif issues:
        status = "needs_reconciliation"
    else:
        status = "completed"
    return {
        "run_id": run_id, "status": status, "exit_code": EXIT_CODES[status], "issues": issues,
        "counts": {"definite": len(definite), "unclear": len(issues) - len(definite)},
        "totals": {
            "calls": len(rows_by_id),
            "known_actual_usd": round(known_actual, 8),
            "charged_usd": round(charged, 8),
            "open_reserved_usd": round(open_reserved, 8),
            "actual_total_usd": None if unknown else round(known_actual, 8),
        },
        "cap_usd": cap_usd,
        "held_usd": round(total_held, 8),
    }


def check_cap(cap_usd: float, *, rows: list[dict[str, Any]]) -> bool:
    """The cap check used by the reconciliation, on its own: the run never holds more than its cap."""
    held = sum(Decimal(str(r.get("charged_usd") or 0)) + (Decimal(str(r.get("reserved_usd") or 0))
               if r.get("state") == "reserved" else Decimal(0)) for r in rows)
    return float(held) <= cap_usd + 1e-9 and not math.isnan(float(held))
