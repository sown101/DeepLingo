# Authorized 6B-2F P1/P2 mandatory stop gate

2026-10-01. Owner authorized only development sqlcckgdfxyrepqawahn/current broker.
Extends the existing F01–F24/S01–S05 matrix with the mandatory pool assessment,
BEFORE injecting faults. No schema/pool/production change. Run this first: a
confirmed P2 failure stops remaining certification instead of continuing to PASS.

| ID | Subsystem | Injected fault | Before recovery | Recovery authority | Expected terminal | Duplicate tolerance | Integrity invariant | Evidence |
|---|---|---|---|---|---|---|---|---|
| P1 | Current threads pool, single queue2/prefetch1 | First transcript source invocation blocks indefinitely after real claim | Epoch1 running/product processing; one busy slot | Existing Beat/DB-clock expiry/current task, remaining slot | Healthy and successor content ready while original thread remains blocked | Recovered successor may recompute; no duplicate canonical occurrence | I1/I2/I3/I7/I10; fresh ownership and one downstream intent | Actual worker inspect, message5/10 limits, claim/lease DB times, Beat execution/task IDs, canonical counts |
| P2 | Same pool, no independent recovery executor | Block second transcript source; reveal a newly admitted due intent, no immediate publish | Two blocked execution slots; pending epoch0 accepted intent | Configured proof-message time limits and ordinary Beat/reconciler | Slots must release automatically / recovery capacity must progress; otherwise FAIL | Beat receipts may accumulate, not count as executed recovery | I2/I10: no indefinite accepted-work strand | Two actual Beat publications, worker alive/active2, message hard10 exceeded, due intent unchanged, expired running lease not recovered |

Fixture set: one learner, four exclusive Videos (hang_a, healthy, hang_b, due).
Actual production Content tasks/repositories/RPCs/pipelines. Existing deterministic
source/enrichment from 2E reused only in process composition; epoch1 hang hook has
no self-release. Short lease15 only in proof children using existing dev capability.
Messages for the two hangs request soft5/hard10; production defaults1500/1800 remain.
This tests whether current threads pool enforces task deadlines, not total provider
latency or an actual1800-second wall-clock run. Keep true indefinite wait after the
short hard deadline. Never treat controller termination as automatic recovery.

Worker/API/Beat child source SHA must match parent; no remote existing workers,
queue lists/unacked or existing intents permitted before provisioning. Stop on
ownership/cleanliness ambiguity. Exact user nonce/Video IDs journaled outside source.
P2 observes >=2 actual Beat publications after all slots blocked. It must also show
the recoverable intent at epoch0/pending and no replacement executor. Freeze audited
failure state BEFORE owned-process kill, then delete only manifest rows, reference-
check own Concept/LO, revoke/delete Auth, match residual task receipts by exact IDs.
No queue purge or manual recovery. Shared hashes independently checked afterward.

The owner authorization explicitly forbids switching pools to gain PASS. If P2
fails, report CONFIRMED RELEASE BLOCKER and NOT COMPLETE; propose but do not implement
supported process pool / independent recovery capacity / supervisor alternatives.
