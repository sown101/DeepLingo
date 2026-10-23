"""M2.3c enforce accounting: reconcile one run's journal with its ledger rows. Pure logic; no database, no model.

Every discrepancy is an issue with a class and a status effect:
- `definite`: the journal and the ledger contradict each other, or money moved without a recorded cause. Status `failed`.
- `unclear`: the outcome is not known yet (an open or expired reservation, an unknown cost, an answer or reservation with
  no journaled follow-up, an interrupted case). Status `needs_reconciliation`.
- `missing`: evidence the manifest's plan says must exist does not (a planned case never started, no end of the run).
  Status `interrupted` when the run has no end record, otherwise `needs_reconciliation`.

Statuses, in precedence order: `not_run` (no case started and no end record), `failed`, `interrupted`,
`needs_reconciliation`, `completed`. Totals with any unknown cost (reserved, expired, or settled without an actual cost)
are null; nothing unknown is summed as zero. A released call with a zero charge is a confirmed zero.

Correlation of a provider attempt with its ledger call is by the call's id as the run journaled it: the transport's
settle carries the id, and the settle must come after the attempt inside the same case, with the same HTTP status and
total tokens as the answer. A settle without a unique match, or an attempt without a settle, is an issue; the ledger row
is then compared with the values that were journaled for that id. Ledger rows are matched to the run by their key and
by the scope ids the journal recorded; a row that is in the run's scope but not journaled is a definite issue.
"""
from __future__ import annotations

import math
from typing import Any

DEFINITE, UNCLEAR, MISSING = "definite", "unclear", "missing"
BUDGET_REFUSAL_CODES = ("DL101", "DL103")  # exhausted, scope locked: the ledger refused before reserving anything
EXIT_CODES = {"completed": 0, "needs_reconciliation": 3, "interrupted": 3, "not_run": 3, "failed": 5}


def _f(value: Any) -> float | None:
    return None if value is None else float(value)


def _close(a: Any, b: Any, tol: float = 1e-8) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=tol)


def account(manifest: dict[str, Any], events: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []

    def issue(cls: str, code: str, detail: str, case: str | None = None, call_id: str | None = None) -> None:
        issues.append({"class": cls, "code": code, "case": case, "call_id": call_id, "detail": detail})

    planned = list(manifest.get("cases", []))
    expected_keys = {name: str(key) for name, key in manifest.get("case_keys", {}).items()}
    starts = {e["case"]: e for e in events if e["event"] == "case_start"}
    ends = {e["case"]: e for e in events if e["event"] == "case_end"}
    run_end = next((e for e in events if e["event"] == "run_end"), None)
    stopped_run = run_end.get("stopped_run") if run_end else None
    key_of = {case: str(e["key"]) for case, e in starts.items()}

    case_states: dict[str, str] = {}
    for name in planned:
        if name in starts:
            if str(starts[name]["key"]) != expected_keys.get(name, str(starts[name]["key"])):
                issue(DEFINITE, "key_mismatch", f"journal key for {name} differs from the saved key", case=name)
            if name in ends:
                case_states[name] = "ended"
            else:
                case_states[name] = "interrupted"
                issue(UNCLEAR, "case_not_ended", f"{name} started but has no case_end: interrupted", case=name)
        elif run_end is not None and stopped_run is not None and planned.index(name) > planned.index(stopped_run):
            case_states[name] = "not_started_after_stop"
        elif run_end is not None:
            case_states[name] = "missing_evidence"
            issue(MISSING, "case_missing", f"{name} is planned but has no case_start in the journal", case=name)
        else:
            case_states[name] = "not_started"
    for name in starts:
        if name not in planned:
            issue(DEFINITE, "unplanned_case", f"journal records {name}, which the manifest does not plan", case=name)
    if run_end is None and any(e["event"] == "case_start" for e in events):
        issue(UNCLEAR, "run_not_ended", "the run has no run_end record: it stopped before finishing")

    # Reserves and settles, by id, as the run journaled them.
    reserve_begin: dict[str, dict[str, Any]] = {}
    reserve_ok: dict[str, dict[str, Any]] = {}
    refused_reserves: set[str] = set()
    settle_begin: dict[str, dict[str, Any]] = {}
    settle_ok: dict[str, dict[str, Any]] = {}
    for e in events:
        if e["event"] == "rpc_reserve_begin":
            reserve_begin[str(e["p_id"])] = e
        elif e["event"] == "rpc_reserve_ok":
            reserve_ok[str(e["id"])] = e
        elif e["event"] == "rpc_reserve_error" and str(e.get("code")) in BUDGET_REFUSAL_CODES:
            refused_reserves.add(str(e.get("p_id")))  # refused by the budget: nothing was reserved, so no row is expected
        elif e["event"] == "rpc_settle_begin":
            settle_begin[str(e["p_id"])] = e
        elif e["event"] == "rpc_settle_ok":
            settle_ok[str(e["id"])] = e
        elif e["event"] == "rpc_settle_error":
            issue(UNCLEAR, "settle_error", f"a settle for {e.get('case')} failed ({e.get('error')})", case=e.get("case"))
    for cid, e in reserve_begin.items():
        if cid not in reserve_ok and cid not in refused_reserves:
            issue(UNCLEAR, "reserve_outcome_unknown", "a reserve was sent but its outcome was not journaled", case=e.get("case"), call_id=cid)
    for cid, e in settle_begin.items():
        if cid not in reserve_begin:
            issue(DEFINITE, "settle_without_reservation", "a settle names an id no reserve in this run sent", case=e.get("case"), call_id=cid)
        if cid not in settle_ok:
            issue(UNCLEAR, "settle_outcome_unknown", "a settle was sent but its outcome was not journaled", case=e.get("case"), call_id=cid)

    # Attempts correlated with settles: inside the same case, after the attempt and before the next one, same status and tokens.
    paired: dict[str, str] = {}
    attempts_per_case: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        if e["event"] == "provider_attempt":
            attempts_per_case.setdefault(e["case"], []).append({"seq": e["seq"], "case": e["case"], "answer": None, "error": None})
    for e in events:
        if e["event"] == "provider_answer":
            for a in attempts_per_case.get(e["case"], []):
                if a["seq"] < e["seq"] and a["answer"] is None and a["error"] is None:
                    a["answer"] = e
                    break
        if e["event"] == "provider_error":
            for a in attempts_per_case.get(e["case"], []):
                if a["seq"] < e["seq"] and a["answer"] is None and a["error"] is None:
                    a["error"] = e
                    break
    for case, attempts in attempts_per_case.items():
        end_seq = ends[case]["seq"] if case in ends else float("inf")
        for i, a in enumerate(attempts):
            window_end = attempts[i + 1]["seq"] if i + 1 < len(attempts) else end_seq
            if a["answer"] is None and a["error"] is None:
                issue(UNCLEAR, "attempt_without_outcome", "an attempt has no answer or error journaled", case=case)
                continue
            candidates = []
            for cid, s in settle_begin.items():
                if s["case"] != case or not (a["seq"] < s["seq"] < window_end):
                    continue
                if a["answer"] is not None:
                    usage = a["answer"].get("usage") or {}
                    if str(s.get("p_http_status")) == str(a["answer"].get("status")) and \
                            str(s.get("p_total_tokens")) == str(usage.get("total_tokens")):
                        candidates.append(cid)
                elif s.get("p_http_status") in (None, "None"):
                    candidates.append(cid)
            if len(candidates) == 1:
                paired[candidates[0]] = case
            elif not candidates:
                issue(UNCLEAR, "attempt_not_settled", "an attempt has no settle journaled after it with the same status and tokens", case=case)
            else:
                issue(UNCLEAR, "attempt_ambiguous", "an attempt matches more than one settle; nothing was assumed", case=case)
    for cid, s in settle_begin.items():
        if cid not in paired:  # a settle with no attempt in its case, in any case
            issue(DEFINITE, "settle_without_attempt", "a settle was journaled with no matching provider attempt", case=s["case"], call_id=cid)

    # Ledger rows against what the journal recorded for their ids.
    run_scopes = {str(e["scope_id"]) for e in reserve_ok.values() if e.get("scope_id")}
    journaled_ids = set(reserve_begin) | set(reserve_ok)
    rows_by_id = {str(r["id"]): r for r in rows}
    for cid, begin in reserve_begin.items():
        if cid not in rows_by_id and cid in reserve_ok:
            issue(DEFINITE, "reservation_missing_in_ledger", "the journal has an accepted reserve with no ledger row", case=begin.get("case"), call_id=cid)
    for r in rows:
        cid = str(r["id"])
        case = next((c for c, k in key_of.items() if k == str(r.get("work_key"))), None)
        if str(r.get("work_key")) not in key_of.values() and str(r.get("scope_id")) not in run_scopes:
            issue(DEFINITE, "row_outside_run", "a ledger row names a key this run did not use", call_id=cid)
            continue
        if cid not in journaled_ids:
            issue(DEFINITE, "unjournaled_row", "a ledger row in this run's scope has no journaled reserve", case=case, call_id=cid)
            continue
        begin = reserve_begin.get(cid, {})
        if str(r.get("work_key")) != str(begin.get("p_work_key")):
            issue(DEFINITE, "row_key_mismatch", "the row's key differs from the key the reserve sent", case=begin.get("case"), call_id=cid)
        for field, sent in (("scope_id", begin.get("p_scope_id")), ("model", begin.get("p_model")),
                            ("provider", begin.get("p_provider")), ("price_version", begin.get("p_price_version")),
                            ("kind", begin.get("p_kind"))):
            if str(r.get(field)) != str(sent):
                issue(DEFINITE, f"reserve_{field}_mismatch", f"the row's {field} is {r.get(field)!r}, the reserve sent {sent!r}",
                      case=begin.get("case"), call_id=cid)
        if not _close(r.get("reserved_usd"), begin.get("p_amount_usd")):
            issue(DEFINITE, "reserved_amount_mismatch", "the row's reservation differs from the amount sent", case=begin.get("case"), call_id=cid)
        if str(r.get("price_version")) != str(manifest.get("price_version")):
            issue(DEFINITE, "price_version_mismatch", f"the row was priced with {r.get('price_version')!r}", case=begin.get("case"), call_id=cid)
        s = settle_begin.get(cid)
        state = r.get("state")
        if state == "reserved":
            issue(UNCLEAR, "open_reservation", "the reservation is still open; its cost is unknown", case=begin.get("case"), call_id=cid)
        elif state == "expired":
            issue(UNCLEAR, "expired_cost_unknown", "the reservation expired without a settle; its cost is unknown (charged its reservation)", case=begin.get("case"), call_id=cid)
        elif state == "released":
            if not _close(r.get("charged_usd"), 0.0):
                issue(DEFINITE, "released_with_charge", "a released call carries a charge", case=begin.get("case"), call_id=cid)
        elif state == "settled":
            if r.get("bound_violation"):
                issue(DEFINITE, "overrun", "the cost exceeded the reservation's bound", case=begin.get("case"), call_id=cid)
            if r.get("settle_conflict"):
                issue(UNCLEAR, "settle_conflict", "a second settle disagreed with the first", case=begin.get("case"), call_id=cid)
            if r.get("late_actual_usd") is not None:
                issue(UNCLEAR, "late_actual", "a late actual cost arrived after expiry", case=begin.get("case"), call_id=cid)
            if r.get("actual_usd") is None:
                issue(UNCLEAR, "unknown_cost", "settled with an unknown cost (kept null)", case=begin.get("case"), call_id=cid)
            elif not _close(r.get("charged_usd"), r.get("actual_usd")):
                issue(DEFINITE, "charge_mismatch", "the charge differs from the actual cost", case=begin.get("case"), call_id=cid)
            if s is not None and cid in settle_ok:
                if str(r.get("total_tokens")) != str(s.get("p_total_tokens")):
                    issue(DEFINITE, "token_mismatch", f"the row has {r.get('total_tokens')} tokens, the settle sent {s.get('p_total_tokens')}",
                          case=begin.get("case"), call_id=cid)
                if str(r.get("http_status")) != str(s.get("p_http_status")):
                    issue(DEFINITE, "status_mismatch", "the row's HTTP status differs from the settle", case=begin.get("case"), call_id=cid)
                sent_actual = s.get("p_actual_usd")
                if sent_actual is None and r.get("actual_usd") is not None:
                    issue(DEFINITE, "actual_mismatch", "the settle sent no cost but the row has one", case=begin.get("case"), call_id=cid)
                elif sent_actual is not None and not _close(r.get("actual_usd"), sent_actual):
                    issue(DEFINITE, "actual_mismatch", f"the row has cost {r.get('actual_usd')}, the settle sent {sent_actual}",
                          case=begin.get("case"), call_id=cid)
        else:
            issue(DEFINITE, "unknown_state", f"the row is in state {state!r}", case=begin.get("case"), call_id=cid)

    # Totals: null whenever any cost is unknown, reserved or expired.
    unknown_rows = [r for r in rows if r.get("state") in ("reserved", "expired") or
                    (r.get("state") == "settled" and r.get("actual_usd") is None)]
    known_actual = sum(float(r["actual_usd"]) for r in rows if r.get("state") == "settled" and r.get("actual_usd") is not None)
    totals = {
        "calls": len(rows),
        "charged_confirmed_usd": round(sum(float(r["charged_usd"] or 0) for r in rows
                                           if r.get("state") in ("settled", "released")), 8),
        "known_actual_usd": round(known_actual, 8),
        "actual_total_usd": None if unknown_rows else round(known_actual, 8),
        "open_reserved_usd": round(sum(float(r["reserved_usd"]) for r in rows if r.get("state") == "reserved"), 8),
        "expired_unknown_usd": round(sum(float(r["reserved_usd"]) for r in rows if r.get("state") == "expired"), 8),
        "confirmed_zero_releases": sum(1 for r in rows if r.get("state") == "released"),
    }
    definite = [i for i in issues if i["class"] == DEFINITE]
    unclear = [i for i in issues if i["class"] in (UNCLEAR, MISSING)]
    if not starts and run_end is None and not rows:
        status = "not_run"
    elif definite:
        status = "failed"
    elif run_end is None or any(s == "interrupted" for s in case_states.values()):
        status = "interrupted"
    elif unclear:
        status = "needs_reconciliation"
    else:
        status = "completed"
    return {"status": status, "exit_code": EXIT_CODES[status], "issues": issues, "case_states": case_states,
            "paired_attempts": len(paired), "totals": totals,
            "counts": {"definite": len(definite), "unclear": len(unclear)}}
