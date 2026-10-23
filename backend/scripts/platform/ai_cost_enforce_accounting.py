"""M2.3c enforce accounting: reconcile one run's journal with its ledger rows, in both directions. Pure logic.

Correlation identity. The run gives each reservation one id (the ledger's `id`). That id is carried, unchanged, through
every layer: the reserve RPC (`rpc_reserve_begin/ok`), the provider attempt and its answer (`call_id` on
`provider_attempt`, taken from the reservation the ledger last confirmed for that case), the settle RPC (`p_id`), and the
ledger row (`id`). Matching is by that identity. No matching is done by sequence position or by totals.

Evidence matrix. Every ledger row must be supported by journal evidence for its state, and every journal outcome must be
found in the ledger with the same state and values:
- `settled`: a reserve, an attempt with an answer or error, a settle that was sent and acknowledged, and a row whose
  tokens, HTTP status and cost equal what the settle sent;
- `released`: an acknowledged release and no attempt; the row's charge is zero and its cost is absent;
- `expired` and `reserved`: an acknowledged reserve and no acknowledged settle; the cost is unknown and stays null;
- a settle, release or attempt the ledger does not show, or a row the journal does not show, is a definite issue.

Classes: `definite` (the journal and the ledger contradict each other, or money moved without a recorded cause; status
`failed`), `unclear` (not yet provable; status `needs_reconciliation`), `missing` (planned evidence absent; status
`needs_reconciliation`, or `interrupted` when the run has no end record).

Statuses, in precedence order: `not_run`, `failed`, `interrupted`, `needs_reconciliation`, `completed`.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

DEFINITE, UNCLEAR, MISSING = "definite", "unclear", "missing"
BUDGET_REFUSAL_CODES = ("DL101", "DL103")  # exhausted, scope locked: refused before anything was reserved
TOKEN_FIELDS = (("prompt_tokens", "p_prompt_tokens"), ("output_tokens", "p_output_tokens"), ("total_tokens", "p_total_tokens"))
EXIT_CODES = {"completed": 0, "needs_reconciliation": 3, "interrupted": 3, "not_run": 3, "failed": 5}


def _int(value: Any) -> int | None:
    """Tokens as recorded. None (missing) is kept distinct from 0 (a real zero)."""
    if value is None or value in ("None", ""):
        return None
    return int(float(value))


def _usd(value: Any) -> float | None:
    if value is None or value in ("None", ""):
        return None
    return float(value)


def _close(a: float | None, b: float | None, tol: float = 1e-8) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=tol)


def account(manifest: dict[str, Any], events: list[dict[str, Any]], rows: list[dict[str, Any]], *,
            prices: dict[str, Any] | None = None) -> dict[str, Any]:
    """`prices` maps a model name to an object with `cost(prompt_tokens, output_tokens)`, the app's `ModelPrice`. When it
    is given, every settled cost is recomputed from its own token counts; when a model is missing from it, that is
    reported as unclear."""
    issues: list[dict[str, Any]] = []

    def issue(cls: str, code: str, detail: str, case: str | None = None, call_id: str | None = None) -> None:
        issues.append({"class": cls, "code": code, "case": case, "call_id": call_id, "detail": detail})

    # --- run level: cases planned, started, ended, and the run's end
    planned = list(manifest.get("cases", []))
    expected_keys = {name: str(key) for name, key in manifest.get("case_keys", {}).items()}
    starts = {e["case"]: e for e in events if e["event"] == "case_start"}
    ends = {e["case"]: e for e in events if e["event"] == "case_end"}
    run_end = next((e for e in events if e["event"] == "run_end"), None)
    stopped_run = run_end.get("stopped_run") if run_end else None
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
    for e in events:
        if "case" not in e or e["event"] == "case_start":
            continue
        if e["case"] not in starts:
            issue(DEFINITE, "event_without_case_start", f"{e['event']} belongs to a case the journal never started",
                  case=e["case"], call_id=None if e.get("p_id") is None and e.get("call_id") is None else str(e.get("p_id") or e.get("call_id")))
        elif str(e.get("key")) != str(starts[e["case"]]["key"]):
            issue(DEFINITE, "event_key_mismatch", f"{e['event']} carries a key other than its case's key", case=e["case"],
                  call_id=None if e.get("p_id") is None and e.get("call_id") is None else str(e.get("p_id") or e.get("call_id")))
    if run_end is None and starts:
        issue(UNCLEAR, "run_not_ended", "the run has no run_end record: it stopped before finishing")

    # --- the journal's RPC evidence, by id
    reserve_begin: dict[str, dict[str, Any]] = {}
    reserve_ok: dict[str, list[dict[str, Any]]] = defaultdict(list)
    refused: set[str] = set()
    reserve_failed: dict[str, dict[str, Any]] = {}
    settle_begin: dict[str, list[dict[str, Any]]] = defaultdict(list)
    settle_ok: dict[str, list[dict[str, Any]]] = defaultdict(list)
    release_begin: dict[str, dict[str, Any]] = {}
    release_ok: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        name = e["event"]
        if name == "rpc_reserve_begin":
                # The ledger retries a reserve with the same id until it has an answer; the id makes the retries idempotent, so a
            # repeated begin is not evidence of a second reservation. The outcome decides.
            reserve_begin.setdefault(str(e["p_id"]), e)
        elif name == "rpc_reserve_ok":
            reserve_ok[str(e["id"])].append(e)
        elif name == "rpc_reserve_error":
            if str(e.get("code")) in BUDGET_REFUSAL_CODES:
                refused.add(str(e.get("p_id")))
            else:
                reserve_failed[str(e.get("p_id"))] = e
        elif name == "rpc_settle_begin":
            settle_begin[str(e["p_id"])].append(e)
        elif name == "rpc_settle_ok":
            settle_ok[str(e["id"])].append(e)
        elif name == "rpc_release_begin":
            release_begin.setdefault(str(e["p_id"]), e)
        elif name == "rpc_release_ok":
            release_ok[str(e["id"])].append(e)
    for cid, acks in reserve_ok.items():
        sent = reserve_begin.get(cid)
        if sent is None:
            issue(DEFINITE, "reserve_ack_without_send", "a reserve was acknowledged but never journaled as sent", case=acks[0].get("case"), call_id=cid)
        elif acks[0].get("case") != sent.get("case") or str(acks[0].get("key")) != str(sent.get("key")):
            issue(DEFINITE, "reserve_identity_mismatch", "the reserve acknowledgement belongs to another case or key", case=sent.get("case"), call_id=cid)
    for cid, acks in settle_ok.items():
        sent = (settle_begin.get(cid) or [None])[0]
        if sent is None:
            issue(DEFINITE, "settle_ack_without_send", "a settle was acknowledged but never journaled as sent", case=acks[0].get("case"), call_id=cid)
        elif acks[0].get("case") != sent.get("case") or str(acks[0].get("key")) != str(sent.get("key")):
            issue(DEFINITE, "settle_identity_mismatch", "the settle acknowledgement belongs to another case or key", case=sent.get("case"), call_id=cid)
    for cid, acks in release_ok.items():
        sent = release_begin.get(cid)
        if sent is None:
            issue(DEFINITE, "release_ack_without_send", "a release was acknowledged but never journaled as sent", case=acks[0].get("case"), call_id=cid)
    for label, table in (("reserve acknowledgement", reserve_ok), ("settle", settle_begin),
                         ("settle acknowledgement", settle_ok), ("release acknowledgement", release_ok)):
        for cid, items in table.items():
            if len(items) > 1:
                issue(DEFINITE, "duplicate_evidence", f"the journal holds {len(items)} {label}s for one id", call_id=cid)

    # --- attempts and their outcomes, matched by call id; the case and key of each side must agree
    attempts: list[dict[str, Any]] = []
    for e in events:
        if e["event"] == "provider_attempt":
            attempts.append({"case": e["case"], "key": str(e.get("key")), "seq": e["seq"], "call_id": e.get("call_id"),
                             "answer": None, "error": None})
    for o in (e for e in events if e["event"] in ("provider_answer", "provider_error")):
        oid = o.get("call_id")
        if oid is None:
            issue(UNCLEAR, "outcome_without_call_id", "an answer or error was journaled without the call id it belongs to", case=o["case"])
            continue
        same_id = [x for x in attempts if str(x["call_id"]) == str(oid)]
        if any(x["case"] != o["case"] or x["key"] != str(o.get("key")) for x in same_id):
            # The id belongs to another case or key: this is an identity error, whether or not that attempt is still open.
            issue(DEFINITE, "outcome_identity_mismatch", "the answer or error belongs to another case or key than its attempt",
                  case=o["case"], call_id=str(oid))
            continue
        open_matches = [x for x in same_id if x["answer"] is None and x["error"] is None]
        if not open_matches:
            issue(DEFINITE, "outcome_without_attempt", "an answer or error names a call id with no open attempt", case=o["case"], call_id=str(oid))
            continue
        x = open_matches[0]
        if x["case"] != o["case"] or x["key"] != str(o.get("key")):
            issue(DEFINITE, "outcome_identity_mismatch", "the answer or error belongs to another case or key than its attempt",
                  case=o["case"], call_id=str(oid))
            continue
        if o["seq"] < x["seq"]:
            issue(DEFINITE, "outcome_before_attempt", "an answer or error precedes its attempt", case=o["case"], call_id=str(oid))
            continue
        x["answer" if o["event"] == "provider_answer" else "error"] = o
    attempts_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in attempts:
        if x["answer"] is None and x["error"] is None:
            issue(UNCLEAR, "attempt_without_outcome", "an attempt has no answer or error with its call id", case=x["case"],
                  call_id=None if x["call_id"] is None else str(x["call_id"]))
        if x["call_id"] is None:
            issue(UNCLEAR, "attempt_without_call_id", "an attempt was journaled without the call id it was made under", case=x["case"])
        else:
            attempts_by_id[str(x["call_id"])].append(x)
    for cid, items in attempts_by_id.items():
        if len(items) > 1:
            issue(DEFINITE, "duplicate_attempt", f"the call id was attempted {len(items)} times", call_id=cid)

    # The reserve and the settle of an attempt's call must belong to the same case and key as the attempt.
    for cid, items in attempts_by_id.items():
        x = items[0]
        for label, record in (("reserve", reserve_begin.get(cid)), ("settle", (settle_begin.get(cid) or [None])[0])):
            if record is not None and (record.get("case") != x["case"] or str(record.get("key")) != x["key"]):
                issue(DEFINITE, f"{label}_identity_mismatch", f"the {label} of this call belongs to another case or key",
                      case=x["case"], call_id=cid)

    # --- attempt against its settle, by call id; status and token values compared field by field
    for cid, items in attempts_by_id.items():
        a = items[0]
        if cid not in reserve_ok:
            issue(DEFINITE, "attempt_without_reservation", "an attempt names a call the journal never saw reserved", case=a["case"], call_id=cid)
        settles = settle_begin.get(cid, [])
        if not settles:
            if a["answer"] is not None or a["error"] is not None:
                issue(UNCLEAR, "attempt_not_settled", "the attempt has an outcome but no settle is journaled for its call id", case=a["case"], call_id=cid)
            continue
        s = settles[0]
        if a["answer"] is not None:
            answer = a["answer"]
            if str(s.get("p_http_status")) != str(answer.get("status")):
                issue(DEFINITE, "status_mismatch", f"the answer was HTTP {answer.get('status')}, the settle sent {s.get('p_http_status')}",
                      case=a["case"], call_id=cid)
            # The app records output as total minus prompt (reasoning included), so the answer's output is derived the same
            # way. A missing usage stays None on every field; a usage of zero stays 0.
            usage = answer.get("usage") if isinstance(answer.get("usage"), dict) else {}
            prompt_a, total_a = _int(usage.get("prompt_tokens")), _int(usage.get("total_tokens"))
            answered_values = {"prompt_tokens": prompt_a,
                               "output_tokens": None if None in (prompt_a, total_a) else total_a - prompt_a,
                               "total_tokens": total_a}
            for field, sent_field in TOKEN_FIELDS:
                answered = answered_values[field]
                sent = _int(s.get(sent_field))
                if answered is None and sent is None:
                    issue(UNCLEAR, "usage_missing", f"the provider reported no {field}; the cost cannot be proven", case=a["case"], call_id=cid)
                elif answered != sent:
                    issue(DEFINITE, "answer_settle_mismatch", f"{field}: the answer had {answered}, the settle sent {sent}", case=a["case"], call_id=cid)
        elif a["error"] is not None and s.get("p_http_status") not in (None, "None"):
            issue(DEFINITE, "error_settle_status", "a failed attempt was settled with an HTTP status", case=a["case"], call_id=cid)
    for cid, settles in settle_begin.items():
        if cid not in attempts_by_id:
            issue(DEFINITE, "settle_without_attempt", "a settle was sent with no provider attempt under its call id", case=settles[0]["case"], call_id=cid)
        if not settle_ok.get(cid):
            issue(UNCLEAR, "settle_outcome_unknown", "a settle was sent but its acknowledgement was not journaled", case=settles[0]["case"], call_id=cid)
    for cid, b in reserve_begin.items():
        if cid not in reserve_ok and cid not in refused and cid not in reserve_failed:
            issue(UNCLEAR, "reserve_outcome_unknown", "a reserve was sent but its outcome was not journaled", case=b["case"], call_id=cid)
        if cid in reserve_failed and cid not in reserve_ok:
            issue(UNCLEAR, "reserve_failed_unknown", "a reserve failed without a budget refusal: whether it reached the ledger is unknown", case=b["case"], call_id=cid)
    for cid, b in release_begin.items():
        if not release_ok.get(cid):
            issue(UNCLEAR, "release_outcome_unknown", "a release was sent but its acknowledgement was not journaled", case=b["case"], call_id=cid)
    for cid in release_ok:
        if cid in attempts_by_id:
            issue(DEFINITE, "released_after_attempt", "a call was released although it was attempted", call_id=cid)
    for cid in refused:
        if cid in attempts_by_id:
            issue(DEFINITE, "refused_then_attempted", "a call refused by the budget was attempted anyway", call_id=cid)

    # --- the state the journal's acknowledged RPCs establish for each id
    journal_state: dict[str, str | None] = {}
    for cid in set(reserve_begin) | set(reserve_ok):
        if release_ok.get(cid):
            journal_state[cid] = "released"
        elif settle_ok.get(cid):
            journal_state[cid] = "settled"
        elif reserve_ok.get(cid):
            journal_state[cid] = "reserved"
        else:
            journal_state[cid] = None  # refused, or the reserve outcome is unknown

    # --- journal to ledger: every id the journal acknowledged must have its row
    rows_by_id = {str(r["id"]): r for r in rows}
    acknowledged = sorted(set(reserve_ok) | set(settle_ok) | set(release_ok))
    missing_rows = [cid for cid in acknowledged if cid not in rows_by_id]
    for cid in missing_rows:
        owner = reserve_begin.get(cid) or {}
        issue(DEFINITE, "missing_ledger_row", "the journal acknowledged this call but the ledger has no row for it",
              case=owner.get("case"), call_id=cid)

    for cid, r in rows_by_id.items():
        b = reserve_begin.get(cid)
        if b is None:
            issue(DEFINITE, "unjournaled_row", "a ledger row in this run's scope has no journaled reserve", call_id=cid)
            continue
        case = b["case"]
        if cid in refused:
            issue(DEFINITE, "row_for_refused_reserve", "the budget refused this reserve, yet a ledger row exists", case=case, call_id=cid)
        for field, sent in (("work_key", b.get("p_work_key")), ("scope_id", b.get("p_scope_id")), ("model", b.get("p_model")),
                            ("provider", b.get("p_provider")), ("price_version", b.get("p_price_version")),
                            ("kind", b.get("p_kind"))):
            if str(r.get(field)) != str(sent):
                issue(DEFINITE, f"reserve_{field}_mismatch", f"the row's {field} is {r.get(field)!r}, the reserve sent {sent!r}",
                      case=case, call_id=cid)
        if not _close(_usd(r.get("reserved_usd")), _usd(b.get("p_amount_usd"))):
            issue(DEFINITE, "reserved_amount_mismatch", "the row's reservation differs from the amount sent", case=case, call_id=cid)
        if str(r.get("price_version")) != str(manifest.get("price_version")):
            issue(DEFINITE, "price_version_mismatch", f"the row was priced with {r.get('price_version')!r}", case=case, call_id=cid)
        state = r.get("state")
        journal = journal_state.get(cid)
        # The ledger's state must be the one the journal acknowledged, and each state must have its own evidence.
        if journal == "settled" and state != "settled":
            issue(DEFINITE, "state_mismatch", f"the journal acknowledged a settle, the ledger row is {state!r}", case=case, call_id=cid)
        if journal == "released" and state != "released":
            issue(DEFINITE, "state_mismatch", f"the journal acknowledged a release, the ledger row is {state!r}", case=case, call_id=cid)
        if journal == "reserved" and state not in ("reserved", "expired"):
            issue(DEFINITE, "state_mismatch", f"the journal acknowledged only the reserve, the ledger row is {state!r}", case=case, call_id=cid)
        if state == "settled":
            if not settle_begin.get(cid):
                issue(DEFINITE, "settled_without_settle", "the ledger row is settled but no settle was sent for it", case=case, call_id=cid)
            elif not settle_ok.get(cid):
                issue(UNCLEAR, "settle_evidence_missing", "the ledger row is settled but the settle acknowledgement is not journaled", case=case, call_id=cid)
            if not attempts_by_id.get(cid):
                issue(DEFINITE, "settled_without_attempt", "the ledger row is settled but no provider attempt was journaled for it", case=case, call_id=cid)
        elif state == "released":
            if not release_ok.get(cid) and not release_begin.get(cid):
                issue(DEFINITE, "released_without_release", "the ledger row is released but no release was sent for it", case=case, call_id=cid)
            if not _close(_usd(r.get("charged_usd")), 0.0):
                issue(DEFINITE, "released_with_charge", "a released call carries a charge", case=case, call_id=cid)
            if r.get("actual_usd") is not None:
                issue(DEFINITE, "released_with_cost", "a released call carries an actual cost", case=case, call_id=cid)
        elif state == "expired":
            issue(UNCLEAR, "expired_cost_unknown", "the reservation expired without a settle; its cost is unknown (charged its reservation)", case=case, call_id=cid)
        elif state == "reserved":
            issue(UNCLEAR, "open_reservation", "the reservation is still open; its cost is unknown", case=case, call_id=cid)
        else:
            issue(DEFINITE, "unknown_state", f"the row is in state {state!r}", case=case, call_id=cid)

        # Values of a settled row against the settle that was sent, and against its own token counts.
        if state == "settled":
            s = (settle_begin.get(cid) or [None])[0]
            if r.get("bound_violation"):
                issue(DEFINITE, "overrun", "the cost exceeded the reservation's bound", case=case, call_id=cid)
            if r.get("settle_conflict"):
                issue(UNCLEAR, "settle_conflict", "a second settle disagreed with the first", case=case, call_id=cid)
            if r.get("late_actual_usd") is not None:
                issue(UNCLEAR, "late_actual", "a late actual cost arrived after expiry", case=case, call_id=cid)
            if s is not None:
                sent_actual = _usd(s.get("p_actual_usd"))
                if not _close(_usd(r.get("actual_usd")), sent_actual):
                    issue(DEFINITE, "actual_mismatch", f"the row has cost {r.get('actual_usd')}, the settle sent {sent_actual}",
                          case=case, call_id=cid)
                if str(_int(r.get("http_status"))) != str(_int(s.get("p_http_status"))):
                    issue(DEFINITE, "status_mismatch", "the row's HTTP status differs from the settle", case=case, call_id=cid)
                token_values: dict[str, int | None] = {}
                for row_field, sent_field in TOKEN_FIELDS:
                    row_value, sent_value = _int(r.get(row_field)), _int(s.get(sent_field))
                    token_values[row_field] = row_value
                    if row_value is None and sent_value is None:
                        issue(UNCLEAR, "usage_missing", f"{row_field} is missing on both sides; the cost cannot be proven", case=case, call_id=cid)
                    elif row_value != sent_value:
                        issue(DEFINITE, "tokens_mismatch", f"{row_field}: the ledger has {row_value}, the settle sent {sent_value}",
                              case=case, call_id=cid)
                prompt, output, total = (token_values[k] for k in ("prompt_tokens", "output_tokens", "total_tokens"))
                if None not in (prompt, output, total) and total != prompt + output:
                    issue(DEFINITE, "total_inconsistent", "total_tokens differs from prompt_tokens plus output_tokens", case=case, call_id=cid)
                # A prompt longer than the input bound the run was priced with means the reservation under-counted the request.
                bound = (manifest.get("prices", {}).get(str(r.get("model"))) or {}).get("max_input_tokens")
                if bound is not None and prompt is not None and prompt > int(bound):
                    issue(DEFINITE, "input_bound_exceeded", f"prompt_tokens {prompt} exceed the input bound {bound} the run was priced with",
                          case=case, call_id=cid)
                if prices is not None and None not in (prompt, output) and sent_actual is not None:
                    price = prices.get(str(r.get("model")))
                    if price is None:
                        issue(UNCLEAR, "price_unknown", f"no price is recorded for {r.get('model')!r}; the cost is not recomputed", case=case, call_id=cid)
                    elif not _close(price.cost(prompt, output), sent_actual):
                        issue(DEFINITE, "cost_mismatch", "the actual cost differs from the cost of its own token counts at the recorded price",
                              case=case, call_id=cid)
            if r.get("actual_usd") is None:
                issue(UNCLEAR, "unknown_cost", "settled with an unknown cost (kept null)", case=case, call_id=cid)
            elif not _close(_usd(r.get("charged_usd")), _usd(r.get("actual_usd"))):
                issue(DEFINITE, "charge_mismatch", "the charge differs from the actual cost", case=case, call_id=cid)

    # --- totals: null whenever any cost is unknown
    unknown_rows = [r for r in rows_by_id.values() if r.get("state") in ("reserved", "expired")
                    or (r.get("state") == "settled" and r.get("actual_usd") is None)]
    if missing_rows:  # acknowledged calls with no row: the spend is not fully visible, so the total is not known
        unknown_rows.append({"state": "missing"})
    known_actual = sum(float(r["actual_usd"]) for r in rows_by_id.values()
                       if r.get("state") == "settled" and r.get("actual_usd") is not None)
    totals = {
        "calls": len(rows_by_id),
        "charged_confirmed_usd": round(sum(float(r["charged_usd"] or 0) for r in rows_by_id.values()
                                           if r.get("state") in ("settled", "released")), 8),
        "known_actual_usd": round(known_actual, 8),
        "actual_total_usd": None if unknown_rows else round(known_actual, 8),
        "open_reserved_usd": round(sum(float(r["reserved_usd"]) for r in rows_by_id.values() if r.get("state") == "reserved"), 8),
        "expired_unknown_usd": round(sum(float(r["reserved_usd"]) for r in rows_by_id.values() if r.get("state") == "expired"), 8),
        "confirmed_zero_releases": sum(1 for r in rows_by_id.values() if r.get("state") == "released"),
    }
    definite = [i for i in issues if i["class"] == DEFINITE]
    open_items = [i for i in issues if i["class"] in (UNCLEAR, MISSING)]
    if not starts and run_end is None and not rows_by_id:
        status = "not_run"
    elif definite:
        status = "failed"
    elif run_end is None or any(s == "interrupted" for s in case_states.values()):
        status = "interrupted"
    elif open_items:
        status = "needs_reconciliation"
    else:
        status = "completed"
    return {
        "status": status, "exit_code": EXIT_CODES[status], "issues": issues, "case_states": case_states,
        "correlated_calls": sum(1 for cid in rows_by_id if attempts_by_id.get(cid)), "totals": totals,
        "counts": {"definite": len(definite), "open": len(open_items)},
        "identity": "call id carried through reserve, attempt, settle and ledger row; no sequence or total matching",
    }
