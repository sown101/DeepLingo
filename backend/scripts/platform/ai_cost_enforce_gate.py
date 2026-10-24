"""M2.3c enforce gate: scope reconciliation, the enforce verdict, and the budget cleanup of one trial. Pure logic; no model,
no database.

Three questions, kept apart:
- The enforce verdict (`enforce_verdict`, `scope_reconciles`): did the enforce case pass? Every call settled at a known
  cost that equals what was charged, no overrun, no conflict, and each scope within its cap. A released or expired call
  is not a pass for this verdict.
- The cleanup eligibility (`evidence_reconciles`): is the evidence complete and provable enough to delete the trial's
  rows safely? Each terminal state is checked by its own rule (released, expired, settled with a known or unknown cost).
  A call still `reserved`, a settle conflict, or missing figures stops the cleanup. A bound overrun is recorded and does
  not stop it; the verdict reports it.
- The identity (the plan): ids, kinds and keys of the scopes and of their calls, saved once before the first delete.

Evidence is re-read and saved right before a scope's deletes, and each planned row is compared with its saved evidence
again just before its delete. A row that changed since its evidence was saved stops the cleanup and is kept.
"""
from __future__ import annotations

import json
import math
from typing import Any, Callable

SCOPE_KINDS = ("region_preparation", "video_preparation", "acceptance_run")
TERMINAL_STATES = ("settled", "released", "expired")


class CleanupRefused(SystemExit):
    """Cleanup stopped: a row it cannot prove is the trial's, a state it must not delete under, or evidence that does not
    reconcile."""


def _money(value: Any) -> float | None:
    return None if value is None else float(value)


def scope_reconciles(calls: list[dict[str, Any]]) -> list[str]:
    """The enforce verdict for one scope's calls: empty when every call is settled at a known cost, charged exactly that
    cost, and has neither a bound violation nor a settle conflict. An unknown cost is a problem for the verdict (it is
    kept as null in the evidence, never turned into zero)."""
    problems: list[str] = []
    for call in calls:
        if call.get("state") != "settled":
            problems.append(f"call {call.get('id')} is {call.get('state')}, not settled")
            continue
        if call.get("actual_usd") is None:
            problems.append(f"call {call['id']} settled with an unknown cost")
        elif not math.isclose(_money(call.get("charged_usd")) or 0.0, _money(call["actual_usd"]), rel_tol=0, abs_tol=1e-12):
            problems.append(f"call {call['id']} charged {call.get('charged_usd')} but cost {call['actual_usd']}")
        if call.get("bound_violation") or call.get("settle_conflict"):
            problems.append(f"call {call['id']} has a bound violation or a settle conflict")
    return problems


def enforce_verdict(plan: dict, evidence: dict) -> list[str]:
    """The enforce verdict over the saved evidence of a plan: every planned call proven as `scope_reconciles` requires,
    and each scope's spending within its cap. Empty when the enforce case passed."""
    problems: list[str] = []
    scopes, calls = evidence.get("scopes", {}), evidence.get("calls", {})
    for scope_id, entry in plan["scopes"].items():
        rows = [c for c in calls.values() if c.get("scope_id") == scope_id]
        missing = sorted(set(entry["call_ids"]) - {str(c["id"]) for c in rows})
        if missing:
            problems.append(f"no evidence of calls {missing} under {scope_id}")
        problems += scope_reconciles(rows)
        cap = scopes.get(scope_id, {}).get("cap_usd")
        spent = sum(_money(c.get("charged_usd")) or 0.0 for c in rows)
        if cap is None or spent > cap + 1e-12:
            problems.append(f"budget scope {scope_id} spent {spent} against a cap of {cap}")
    return problems


def call_consistent(call: dict[str, Any]) -> list[str]:
    """Whether one planned call's evidence is provable enough to delete its row. Terminal states are checked by their own
    rule; `reserved` and anything unknown are refused. An unknown cost stays null and is charged its reservation, as the
    ledger charges it. A bound overrun is accepted here (the verdict reports it)."""
    cid = call.get("id")
    state, charged = call.get("state"), _money(call.get("charged_usd"))
    reserved = _money(call.get("reserved_usd"))
    if charged is None or reserved is None:
        return [f"call {cid} has no charged or reserved figure"]
    if state == "reserved":
        return [f"call {cid} is still reserved"]
    if call.get("settle_conflict"):
        return [f"call {cid} has a settle conflict; its cost cannot be proven"]
    if state == "settled":
        expected = reserved if call.get("actual_usd") is None else _money(call["actual_usd"])
        if not math.isclose(charged, expected, rel_tol=0, abs_tol=1e-12):
            return [f"call {cid} settled and charged {charged}, expected {expected}"]
        return []
    if state == "released":
        return [] if math.isclose(charged, 0.0, rel_tol=0, abs_tol=1e-12) else [f"call {cid} released but charged {charged}"]
    if state == "expired":
        return [] if math.isclose(charged, reserved, rel_tol=0, abs_tol=1e-12) else [
            f"call {cid} expired but charged {charged}, not its reservation {reserved}"]
    return [f"call {cid} is in an unknown state {state!r}"]


def evidence_reconciles(plan: dict, evidence: dict) -> list[str]:
    """Problems with the saved evidence for the cleanup: every planned call present and provable (`call_consistent`), and
    each scope's charges within its cap."""
    problems: list[str] = []
    scopes, calls = evidence.get("scopes", {}), evidence.get("calls", {})
    for scope_id, entry in plan["scopes"].items():
        if scope_id not in scopes:
            problems.append(f"no evidence of budget scope {scope_id}")
            continue
        rows = [c for c in calls.values() if c.get("scope_id") == scope_id]
        missing = sorted(set(entry["call_ids"]) - {str(c["id"]) for c in rows})
        if missing:
            problems.append(f"no evidence of calls {missing} under {scope_id}")
        for row in rows:
            problems += call_consistent(row)
        cap = scopes[scope_id].get("cap_usd")
        spent = sum(_money(c.get("charged_usd")) or 0.0 for c in rows)
        if cap is None or spent > cap + 1e-12:
            problems.append(f"budget scope {scope_id} spent {spent} against a cap of {cap}")
    return problems


def plan_trial_budget(snapshot: dict, current: dict, *, trial_keys: dict[str, str], read_calls: Callable) -> dict:
    """The trial's identity: each scope created since the snapshot must have a kind that matches its key in `trial_keys`
    (key -> kind), and every call under it must name that key. Anything else refuses; nothing is deleted. A reserved call
    may be planned: cleanup waits for it to settle or expire."""
    before = set(snapshot.get("scopes", {}))
    problems: list[str] = []
    planned: dict[str, dict[str, Any]] = {}
    for scope_id, row in sorted(current.get("scopes", {}).items()):
        if scope_id in before:
            continue
        key = str(row["scope_key"])
        if row["kind"] not in SCOPE_KINDS or trial_keys.get(key) != row["kind"]:
            problems.append(f"new budget scope {scope_id} ({row['kind']}) is not this trial's: its key is not that kind's")
        else:
            planned[scope_id] = {"kind": row["kind"], "scope_key": key}
    if problems:
        raise CleanupRefused("reconciliation required: " + "; ".join(problems) + " — nothing was deleted")
    for scope_id, entry in planned.items():
        calls = read_calls(scope_id)
        foreign = [c["id"] for c in calls if str(c["work_key"]) != entry["scope_key"]]
        if foreign:
            raise CleanupRefused(f"budget scope {scope_id} holds calls that name another key: {foreign}; nothing was deleted")
        entry["call_ids"] = sorted(str(c["id"]) for c in calls)
    return {"scopes": planned}


def check_plan_against_now(plan: dict, snapshot: dict, current: dict, read_calls: Callable) -> None:
    """Before any delete of a pass: no scope the plan does not name, every planned scope unchanged, and no call that the
    plan does not name under a planned scope. Refuses otherwise."""
    before = set(snapshot.get("scopes", {}))
    planned = plan["scopes"]
    extra = [s for s in current.get("scopes", {}) if s not in before and s not in planned]
    if extra:
        raise CleanupRefused(f"budget scopes {extra} appeared after the identity was saved; nothing was deleted")
    for scope_id, entry in planned.items():
        row = current.get("scopes", {}).get(scope_id)
        if row is not None and (row["kind"] != entry["kind"] or str(row["scope_key"]) != entry["scope_key"]):
            raise CleanupRefused(f"budget scope {scope_id} no longer matches its saved kind and key; nothing was deleted")
        if row is not None:
            _refuse_unplanned_calls(scope_id, entry, read_calls(scope_id), "before the delete")


def _refuse_unplanned_calls(scope_id: str, entry: dict, live: list[dict], when: str) -> None:
    unplanned = [str(c["id"]) for c in live if str(c["id"]) not in entry["call_ids"]]
    if unplanned:
        raise CleanupRefused(f"calls {unplanned} under budget scope {scope_id} were not in the saved identity {when}; "
                             "they were left in place and the cleanup stopped")


def _same_row(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def cleanup_trial_budget(
    *,
    snapshot: dict,
    current: dict,
    trial_keys: dict[str, str],
    store: Any,
    read_calls: Callable[[str], list[dict[str, Any]]],
    read_state: Callable[[], dict],
    delete_call: Callable[[str, str], int],
    delete_scope: Callable[[str], int],
) -> dict:
    """Remove the trial's budget scopes and exactly their planned calls.

    `store` has `load()` and `save(plan)` for the identity, `record_evidence(scopes, calls)` (merging; must succeed before
    any delete of the rows it covers) and `load_evidence()`. The caller reads rows under a lock when the database allows
    it, so a row cannot change between its evidence and its delete; the row comparison below is the check either way.
    """
    plan = store.load()
    if plan is None:
        plan = plan_trial_budget(snapshot, current, trial_keys=trial_keys, read_calls=read_calls)
        store.save(plan)  # if this raises, nothing has been deleted
    check_plan_against_now(plan, snapshot, current, read_calls)

    # Phase 1: re-read the planned rows in full and save them as evidence. A reserved call stops here, before any delete.
    present = read_state().get("scopes", {})
    scope_rows: dict[str, dict] = {}
    call_rows: dict[str, dict] = {}
    for scope_id, entry in plan["scopes"].items():
        if scope_id not in present:
            continue
        live = read_calls(scope_id)
        _refuse_unplanned_calls(scope_id, entry, live, "before the delete")
        planned_live = [c for c in live if str(c["id"]) in entry["call_ids"]]
        for c in planned_live:
            problems = call_consistent(c)
            if any("still reserved" in p for p in problems):
                raise CleanupRefused(f"a planned call under {scope_id} is still reserved; nothing was deleted")
            if any("settle conflict" in p for p in problems):
                raise CleanupRefused(f"{problems[0]}; nothing was deleted")
        scope_rows[scope_id] = dict(present[scope_id])
        call_rows.update({str(c["id"]): dict(c) for c in planned_live})
    if scope_rows or call_rows:
        store.record_evidence(scope_rows, call_rows)  # if this raises, nothing has been deleted

    # Phase 2: for each scope, check the planned rows against their evidence, then delete them and the scope.
    saved = store.load_evidence()["calls"]
    summary: dict[str, Any] = {"scopes_removed": [], "calls_removed": 0}
    for scope_id, entry in plan["scopes"].items():
        if scope_id not in read_state().get("scopes", {}):
            continue  # removed by an earlier pass of the same plan
        live = read_calls(scope_id)
        _refuse_unplanned_calls(scope_id, entry, live, "before the delete")
        for c in live:
            cid = str(c["id"])
            if cid in entry["call_ids"]:
                if cid not in saved or not _same_row(c, saved[cid]):
                    raise CleanupRefused(f"call {cid} changed after its evidence was saved; it was kept and the cleanup stopped")
        for call_id in entry["call_ids"]:
            if any(str(c["id"]) == call_id for c in live):
                if delete_call(scope_id, call_id) != 1:
                    raise CleanupRefused(f"deleting call {call_id} did not change exactly one row")
                summary["calls_removed"] += 1
        remaining = read_calls(scope_id)
        _refuse_unplanned_calls(scope_id, entry, remaining, "during the delete")  # the scope is left in place
        if remaining:
            raise CleanupRefused(f"planned calls {[c['id'] for c in remaining]} are still under {scope_id}")
        if delete_scope(scope_id) != 1:
            raise CleanupRefused(f"deleting budget scope {scope_id} did not change exactly one row")
        summary["scopes_removed"].append(scope_id)

    final = read_state()
    check_plan_against_now(plan, snapshot, final, read_calls)  # nothing new appeared while deleting
    missing = [s for s in snapshot.get("scopes", {}) if s not in final.get("scopes", {})]
    if missing:
        raise CleanupRefused(f"cleanup removed budget scopes that existed before the run: {missing}")
    problems = evidence_reconciles(plan, store.load_evidence())
    if problems:
        raise CleanupRefused("the saved evidence does not reconcile: " + "; ".join(problems))
    summary["snapshot_intact"] = True
    summary["evidence_reconciles"] = True
    summary["enforce_verdict_problems"] = enforce_verdict(plan, store.load_evidence())
    return summary
