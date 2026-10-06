"""Offline 6B-2F plan/evidence coverage gate. Never starts services or accesses secrets.

This does NOT execute live scenarios or establish PostgreSQL correctness. A checked
evidence index is only a completeness gate; the controller must inspect raw proof.
Historical proofs cannot be promoted into a current 6B-2F PASS by this tool.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

PROJECT = "sqlcckgdfxyrepqawahn"
FIELDS = ("scenario_id", "subsystem", "injected_fault", "before_recovery",
          "recovery_authority", "terminal_state", "duplicate_tolerance",
          "integrity_invariant", "evidence_source")

# Matrix defined before any fault execution. Both content stages must be audited
# where applicable; the controller cannot substitute a fake repository.
ROWS = [
    ("F01", "admission", "Lose immediate publish after commit", "Pending durable intent + Library", "Beat / due scanner", "Ready / completed", "Repeated publication allowed", "Same intent and one downstream stage", "RPC commit, publish-failure event, Beat/task timeline, business snapshot"),
    ("F02", "broker", "Scoped real producer connect failure after admission", "Pending intent; bounded producer failure", "Restore scoped connection + Beat", "Ready / completed", "Repeated publication allowed", "No admission rollback or intent loss", "HTTP timing + real Kombu error + DB snapshot + automatic recovery"),
    ("F03", "lease", "Kill owned actor immediately after claim", "Running with committed token/epoch", "Natural expiry + Beat + worker B", "Ready / completed", "Pre-expiry duplicate cannot claim", "Same UUID/generation; fresh epoch/token", "Claim DB timestamp, process exit, expiry, recovery_count, successor"),
    ("F04", "product", "Kill actor after processing projection", "Running and product processing in same claim commit", "Natural expiry + Beat + worker B", "Product exits processing", "Repeated delivery allowed", "No manual product reset or stranded state", "Claim + product snapshot, exit, automatic terminal business snapshot"),
    ("F05", "fencing", "Pause A before write; resume after B success", "A expired; B canonical success", "DB token/epoch fence", "A stale_claim; B unchanged", "Stale attempt rejected", "All business-table hashes unchanged by A", "Both-stage actual RPC rejection + before/after business hashes"),
    ("F06", "fencing", "Resume A with failure after B success", "B completed; A token expired", "Current failure RPC fence", "A stale_claim; B stays success", "Stale failure rejected", "Intent/product/canonical content cannot regress", "record_content_work_failure rejection + complete business hashes"),
    ("F07", "delivery", "Publish same intent twice with separate task IDs", "Duplicate broker messages", "Transactional conditional claim", "One canonical result", "At least two receipts required", "One active owner and downstream logical intent", "Real task IDs, claim results, transcript/LO/downstream counts"),
    ("F08", "dispatch", "Publish succeeds; kill before dispatch ACK", "Pending despite accepted Redis receipt", "Beat republishes same intent", "One canonical result", "Original + republished delivery allowed", "ACK loss cannot duplicate canonical state", "Accepted receipt, producer exit, republish, claim and business counts"),
    ("F09", "retry", "One typed transient error then clear", "Same generation pending with DB future due", "DB schedule + Beat", "Epoch2 completed", "Before-due duplicate not_claimed", "Claim budget cannot reset on publication", "Failure/due snapshot, before-due duplicate, successor epoch"),
    ("F10", "retry", "Stop Worker/Beat while retry is future-due", "Persisted pending / next_retry_at", "Restart fresh Worker/Beat", "Same intent completed", "Repeated publication allowed", "No manual enqueue or due-time edits", "Before-stop DB state, PIDs exit/restart, Beat due dispatch"),
    ("F11", "retry broker", "Scoped publish failure when retry due", "Pending/due durable work", "Later automatic Beat publication", "Same generation completed", "Failed sends consume no claims", "Budget preserved across broker loss", "Due DB state, failed send, unchanged epoch, later receipt/claim"),
    ("F12", "budget", "Always transient both stages", "Pending/backoff between claims", "DB total claim budget", "Transcript epoch4 / prep epoch3 failed", "Two additional Beat cycles cause no claim", "Terminal rows unchanged; no resurrection", "All claim/due timestamps, exhaustion metadata, post-terminal ticks"),
    ("F13", "failure", "Permanent trusted validation error", "First claimed execution fails", "Current fenced failure RPC", "Epoch1 failed", "Later Beat excludes terminal", "Safe product failure; no loop", "Class/code, product state, extra Beat cycles"),
    ("F14", "failure", "Unexpected unclassified exception", "First claimed execution fails", "Unknown-terminal policy", "Epoch1 failed", "Later Beat excludes terminal", "Allowlisted metadata, no raw error/secrets", "Safe failure projection and no later claim"),
    ("F15", "queue", "Poison + healthy concurrent workload", "Two jobs on single queue", "Two slots + durable backoff", "Healthy ready; poison failed", "Duplicate poison does not occupy second owner", "Healthy completes before poison exhaustion", "Effective pool/prefetch, task timeline, healthy/poison terminal audit"),
    ("F16", "retry lease", "Transient epoch1; kill epoch2 owner", "Running same generation on retry", "Expiry + Beat + fresh owner", "Epoch3 completed within original budget", "Stale owner rejected", "Same UUID/gen; recovery_count1; finite claims", "Retry state, process death, replacement token fingerprint, stale rejection"),
    ("F17", "capacity", "49 active; barrier two independent admissions", "One slot, no consuming workers", "Atomic admission advisory lock", "One202 / one503 content_backlog_full", "Reuse at capacity allowed", "Active <=50; loser membership/intent0", "Independent request/PID IDs, race barrier, DB count, loser absence"),
    ("F18", "capacity", "Terminalize one cap fixture with current owner", "50 then49 active", "Original authenticated admission", "New admission202; active50", "Existing accepted resource reusable", "Terminal history does not consume slot", "Terminal receipt, active count, new admission durable row"),
    ("F19", "CAS", "Concurrent validated X/Y with X != Y", "Same owned empty activity", "PostgreSQL first-write CAS", "One persisted, one reused; same winner", "Generation may duplicate", "One unmixed canonical prompt/expected pair", "Independent barrier HTTP actors, candidate/winner hashes, receipts"),
    ("F20", "CAS receipt", "Drop HTTP response after CAS commit", "Canonical present; client unknown outcome", "Fresh request reads canonical", "Reused same winner", "Retry may propose distinct Y", "No overwrite", "Commit checkpoint, lost receipt, fresh process retry, hashes"),
    ("F21", "CAS crash", "Process exit before CAS", "No canonical pair", "New authenticated process retry", "Persisted valid winner", "Retry allowed", "No stranded generating state", "Exit before RPC, DB absence, restart persist receipt"),
    ("F22", "CAS crash", "Process exit after CAS", "Canonical pair committed", "New authenticated process retry", "Reused valid winner", "Retry allowed", "Canonical survives process death", "Exit after RPC, DB presence, restart hash equality"),
    ("F23", "explicit retry", "Owner retries eligible failed generation", "Old terminal row retained", "Authenticated retry + admission RPC", "New gen/UUID; old unchanged", "Reuse current generation on concurrent retry", "Wrong owner denied; no old-history mutation", "Owner/nonowner statuses, old row hash, new gen/UUID"),
    ("F24", "security", "Anon/auth direct table and RPC mutations", "Existing fixture and current protected schema", "ACL/RLS + server ownership", "Denied; no state change", "Repeated attacks denied", "No client claim/retry/CAS/failure authority", "Actual hosted role HTTP errors + DB unchanged hashes; catalog supplement"),
    ("S01", "API restart", "Stop/restart API with pending intent", "DB pending independent of API memory", "Beat/worker", "Ready", "Repeated import reuse allowed", "API process is not work authority", "Pending DB snapshot, API PIDs, automatic terminal result"),
    ("S02", "Worker restart", "Queue work while worker stopped then restart", "Real Redis queued intent UUID", "Worker + conditional claim", "Ready", "Duplicate queued receipts allowed", "Canonical effects unique", "Queued receipt, fresh worker PID/claim/business audit"),
    ("S03", "Beat restart", "Restart Beat before retry due", "DB future next_retry_at", "Fresh Beat schedule reads PostgreSQL", "Same generation ready", "Before-due duplicate blocked", "No Beat-memory schedule authority", "Due time, Beat PIDs/ticks, epoch before/after due"),
    ("S04", "Worker restart", "Restart after claim before completion", "Running lease persists", "Natural expiry + fresh worker/Beat", "Ready", "Old messages cannot bypass lease", "No manual DB reset", "Claim, dead PID, expiry/recovery/claim timestamps"),
    ("S05", "whole service restart", "Stop API/Worker/Beat with durable pending", "No actors; DB pending; queue may be empty", "Restart API/Worker/Beat; automatic scanner", "Ready", "At-least-once tolerated", "No replacement intent/manual enqueue", "All old/new PID handles, DB identity, real Beat recovery"),
]


def matrix():
    return [dict(zip(FIELDS, row, strict=True), status="NOT RUN — 6B-2F",
                 invariants=[f"I{i}" for i in range(1, 11)]) for row in ROWS]


def validate_matrix(rows):
    expected = {f"F{i:02}" for i in range(1, 25)} | {f"S{i:02}" for i in range(1, 6)}
    if len(rows) != 29 or {r.get("scenario_id") for r in rows} != expected:
        raise ValueError("Exactly F01-F24 and S01-S05 required")
    for row in rows:
        if any(not isinstance(row.get(key), str) or not row[key].strip() for key in FIELDS):
            raise ValueError("Incomplete fault plan")


def coverage(index):
    """Offline index completeness only, never a live verdict."""
    rows = deepcopy(index.get("scenarios", []))
    validate_matrix(rows)
    if index.get("round") != "6B-2F" or index.get("project_ref") != PROJECT:
        raise ValueError("Wrong round/project; historical qualification is not current proof")
    missing = [r["scenario_id"] for r in rows
               if r.get("status") != "PASS" or not r.get("evidence_artifact")
               or r.get("evidence_round") != "6B-2F"]
    return {"offline_only": True, "missing_current_evidence": missing,
            "live_verdict": "NOT ESTABLISHED BY INDEX VALIDATION"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "check-index"])
    parser.add_argument("--index", type=Path)
    args = parser.parse_args(argv)
    if args.mode == "plan":
        rows = matrix()
        validate_matrix(rows)
        result = {"round": "6B-2F", "project_ref": PROJECT,
                  "status": "READY FOR 6B-2F LIVE CERTIFICATION — PLAN ONLY",
                  "hosted_authorized": False, "scenarios": rows}
    else:
        if args.index is None:
            parser.error("--index required")
        result = coverage(json.loads(args.index.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
