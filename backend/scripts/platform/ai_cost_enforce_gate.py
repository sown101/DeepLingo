"""M2.3c enforce gate: scope reconciliation and the budget cleanup of one trial. Pure logic; no model, no database.

The caller passes the reads and writes, so the same code runs against the in-memory reference ledger in tests and against
the PostgreSQL adapter in `ai_cost_enforce_db.py`. The live run is a separate step; see
docs/runbooks/m2_3c_enforce_gate_package.md.

Identity is fixed once, before the first delete: a plan of (scope id, kind, scope key) and the ids of its calls, saved by
`store.save` (which must succeed; a failed save deletes nothing). Every later pass works from that saved plan only:
- it never adds a scope, even one with the same kind and key, that appeared after the plan was saved;
- it deletes only the saved call ids; a call that appears under a planned scope stops the cleanup before anything else
  is deleted in that scope, and a call that appears during the delete leaves the scope in place;
- a call still `reserved` (its settle may still come) stops the cleanup: nothing is deleted under an open reservation.
"""
from __future__ import annotations

import math
from typing import Any, Callable

SCOPE_KINDS = ("region_preparation", "video_preparation")


class CleanupRefused(SystemExit):
    """Cleanup stopped: a row it cannot prove is the trial's, or a state it must not delete under."""


def scope_reconciles(calls: list[dict[str, Any]]) -> list[str]:
    """Problems with one scope's calls: empty when every call is settled, charged what it actually cost, and has neither
    a bound violation nor a settle conflict. Each call carries id, state, charged_usd, actual_usd, bound_violation,
    settle_conflict."""
    problems: list[str] = []
    for call in calls:
        if call.get("state") != "settled":
            problems.append(f"call {call.get('id')} is {call.get('state')}, not settled")
            continue
        if not math.isclose(call["charged_usd"], call["actual_usd"], rel_tol=0, abs_tol=1e-12):
            problems.append(f"call {call['id']} charged {call['charged_usd']} but cost {call['actual_usd']}")
        if call.get("bound_violation") or call.get("settle_conflict"):
            problems.append(f"call {call['id']} has a bound violation or a settle conflict")
    return problems


def plan_trial_budget(snapshot: dict, current: dict, *, trial_keys: dict[str, str], read_calls: Callable) -> dict:
    """The trial's budget identity: each scope created since the snapshot must have a kind that matches its key in
    `trial_keys` (key -> kind), and every call under it must name that key. Anything else refuses; nothing is deleted.

    `trial_keys` maps the trial's region id to "region_preparation" and its video id to "video_preparation".
    """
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
        entry["calls"] = [dict(c) for c in calls]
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
    """Remove the trial's budget scopes and exactly their saved calls. `store` has `load()` (the saved plan or None) and
    `save(plan)`; the plan is saved before the first delete and is the only identity used afterwards."""
    plan = store.load()
    if plan is None:
        plan = plan_trial_budget(snapshot, current, trial_keys=trial_keys, read_calls=read_calls)
        for entry in plan["scopes"].values():
            if any(c["state"] == "reserved" for c in entry["calls"]):
                raise CleanupRefused("a planned call is still reserved; wait for its settle or expiry; nothing was deleted")
        store.save(plan)  # if this raises, nothing has been deleted
    check_plan_against_now(plan, snapshot, current, read_calls)

    summary: dict[str, Any] = {"scopes_removed": [], "calls_removed": 0}
    for scope_id, entry in plan["scopes"].items():
        if scope_id not in read_state().get("scopes", {}):
            continue  # removed by an earlier pass of the same plan
        live = read_calls(scope_id)
        _refuse_unplanned_calls(scope_id, entry, live, "before the delete")
        if any(str(c["state"]) == "reserved" for c in live if str(c["id"]) in entry["call_ids"]):
            raise CleanupRefused(f"a planned call under {scope_id} became reserved; nothing further was deleted")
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
    summary["snapshot_intact"] = True
    return summary
