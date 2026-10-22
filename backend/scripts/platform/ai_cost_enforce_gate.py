"""M2.3c enforce gate, offline pieces: scope reconciliation and the budget cleanup of one trial.

Nothing here calls a model or touches a database. The caller passes the reads and writes, so the same code runs against
the in-memory reference ledger in tests and against the real rows in an approved live run. The live run is a separate
step; see docs/runbooks/m2_3c_enforce_gate_package.md.

Identity rule (the same as the record trial): a budget scope is the trial's only if it was created after the snapshot
AND its kind is a preparation kind AND its key is one of the trial's own region or video ids. Anything else refuses the
whole cleanup before a delete. Evidence of a scope and its calls is saved before the first delete of that scope; a later
pass reuses it and never overwrites it.
"""
from __future__ import annotations

import math
from typing import Any, Callable

SCOPE_KINDS = ("region_preparation", "video_preparation")


class CleanupRefused(SystemExit):
    """Cleanup stopped before the delete that would have touched a row it cannot prove is the trial's."""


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


def identify_trial_scopes(snapshot: dict, current: dict, *, trial_keys: set[str]) -> list[str]:
    """The budget scopes created since the snapshot. Each must be the trial's; any other new scope refuses everything."""
    before = set(snapshot.get("scopes", {}))
    problems: list[str] = []
    identified: list[str] = []
    for scope_id, scope in sorted(current.get("scopes", {}).items()):
        if scope_id in before:
            continue
        if scope["kind"] not in SCOPE_KINDS or str(scope["scope_key"]) not in trial_keys:
            problems.append(f"new budget scope {scope_id} is not this trial's")
        else:
            identified.append(scope_id)
    if problems:
        raise CleanupRefused("reconciliation required: " + "; ".join(problems) + " — nothing was deleted")
    return identified


def cleanup_trial_budget(
    *,
    snapshot: dict,
    current: dict,
    trial_keys: set[str],
    read_calls: Callable[[str], list[dict[str, Any]]],
    delete_calls: Callable[[str], int],
    delete_scope: Callable[[str], int],
    read_state: Callable[[], dict],
    evidence: Any,
) -> dict:
    """Remove the trial's budget scopes and their ledger calls, after saving evidence of each scope.

    `evidence` has `get(scope_id)` (None when nothing is saved) and `put(scope_id, record)`. A put that raises stops the
    cleanup before that scope's first delete. Scopes the snapshot already had are never touched.
    """
    summary: dict[str, Any] = {"scopes_removed": [], "calls_removed": 0}
    for scope_id in identify_trial_scopes(snapshot, current, trial_keys=trial_keys):
        calls = read_calls(scope_id)
        foreign = [c["id"] for c in calls if str(c["work_key"]) not in trial_keys]
        if foreign:
            raise CleanupRefused(f"budget scope {scope_id} holds calls that are not this trial's: {foreign}")
        saved = evidence.get(scope_id)
        if saved is None:
            saved = {"scope_id": scope_id, "scope": current["scopes"][scope_id], "calls": calls}
            evidence.put(scope_id, saved)  # saved before the first delete of this scope
        else:
            known = {c["id"] for c in saved["calls"]}
            unsaved = [c["id"] for c in calls if c["id"] not in known]
            if unsaved:
                raise CleanupRefused(f"calls {unsaved} appeared after the evidence was saved; nothing was deleted")
        summary["calls_removed"] += delete_calls(scope_id)
        if read_calls(scope_id):
            raise CleanupRefused(f"budget scope {scope_id} still has calls after the delete; reconcile before retrying")
        if delete_scope(scope_id) != 1:
            raise CleanupRefused(f"deleting budget scope {scope_id} did not change exactly one row")
        summary["scopes_removed"].append(scope_id)
    final = read_state()
    missing = [s for s in snapshot.get("scopes", {}) if s not in final.get("scopes", {})]
    if missing:
        raise CleanupRefused(f"cleanup removed budget scopes that existed before the run: {missing}")
    summary["snapshot_intact"] = True
    return summary
