# B2-05 — Remaining hosted development qualification

2026-10-02. Only authorized missing Phase 1 gates; no migration/schema/RPC/production code change, no Phase 2. Private durable run `eaf0fa55-46de-4cea-8226-66a1a9647e89`.

## A. Verdict

PASS — 6B-2F Phase 1, development only. B2-05 CLOSED; ADR-013 ACCEPTED. Async Reliability remains NOT COMPLETE.

## B. Environment/preflight

[Readonly preflight](remaining-b205-preflight.json): environment development, project hostname/ref `sqlcckgdfxyrepqawahn`, exact approved broker hash guard, Redis reachable; queued/unacked/index 0; ping/stats/active/reserved/scheduled/queues no responding prior worker; intents 0 and stale certification Videos 0. Shared-content full-row fingerprints captured before mutation.

Actual topology: Linux Celery `celery.concurrency.prefork:TaskPool`, parent PID 383, initial children 389/390, concurrency 2, prefetch multiplier 1 (total prefetch count 2), one `celery` queue, separate Beat PID 407 and FastAPI 385. Proof-only soft5/hard10/lease15 and Beat2s preserve hard<lease; production defaults1500/1800/2100 and Beat60s are unchanged. Not staging/production certification.

## C. Prior evidence retained/invalidated

P0/P1/P2 and both-stage fencing retained from `7cb67ef380fc5e80`, validated by [C3 evidence review](prior-evidence-validity-v6b2fc3.json). None rerun. No detected production drift: latest production file modification 2026-10-01T10:18:07.978810Z precedes retained hosted run; C3 and this round changed harness/docs only. Current per-file SHA256 inventory was checked immediately before proof, and the run/actors/final audit shared aggregate SHA256 `51e4404aedfbcbb79a9519ca533c5997604ed0722c73122fe7baf6213e93a37d`. Historical aggregate includes an older harness and differs intentionally; no historical per-file hash comparison is falsely claimed. Historical WSL interruption remains INDETERMINATE.

## D. Transcript repeated-hang timeline

Intent `57a53751-d3a5-447f-adee-7e8d93c38bd6`, generation 1. UTC timeline from independent log/events:

| Epoch | Claim time | Hung child | SIGKILL time | Replacement |
|---|---|---|---|---|
| 1 | 04:47:56 | 390 | 04:48:05.585677 | 412 |
| 2 | 04:49:16 | 415 | 04:49:26.619355 | 442 |
| 3 | 04:51:34 | 442 | 04:51:44.773276 | 492 |
| 4 | 04:55:53 | 493 | 04:56:03.789714 | 585 |

Lease recovery and PostgreSQL backoff alone advance the same logical intent. Final state failed, epoch4/recovery4, failure_class transient/failure_code lease_lost, no next_retry_at. No manual due-time or counter edits.

## E. Transcript claim count

Exactly 4 claims/hangs, epochs1–4, four distinct token fingerprints, same intent/generation. No claim5.

## F. Preparation repeated-hang timeline

Intent `aa6e4f8f-caa8-40d5-bdc1-b6cfba9b9020`, generation 1. Its prerequisite transcript legitimately completed once before preparation faults.

| Epoch | Claim time UTC | Hung child | SIGKILL time UTC | Replacement |
|---|---|---|---|---|
| 1 | 04:47:59 | 389 | 04:48:09.533600 | 415 |
| 2 | 04:49:18 | 412 | 04:49:28.248463 | 443 |
| 3 | 04:51:36 | 443 | 04:51:46.532703 | 493 |

Final preparation state failed, epoch3/recovery3, no next_retry_at. Product terminal fields match the snapshot again before cleanup.

## G. Preparation claim count

Exactly 3 preparation claims/hangs, epochs1–3, three distinct ownership fingerprints, same intent/generation. No claim4.

## H. Child termination/replacement evidence

[Independent audit](remaining-b205-independent-audit.json) confirms seven actual `signal 9 (SIGKILL)` child exits corresponding to all seven hangs. Durable journal checkpoints record removed PIDs, replacement child starts and current persistence. All replacement children have parent383; no Worker parent restart. [Raw redacted live evidence](remaining-b205-hosted-live.json) retains task IDs and claims.

## I. Lease/recovery evidence

Every claim records committed lease expiry in the durable journal. Natural expiry plus Beat/reconciler leaves the original intent/generation, increments epoch/recovery count, sets durable backoff and eventually terminalizes budget exhaustion. Recovery claims occur after persisted due times. Controller observes; it does not reset status, repair leases, republish manually or restart Worker.

## J. Retry-budget persistence

PostgreSQL claim_epoch governs 4/3, not Celery retry headers. Both exhausted rows remained failed with unchanged epochs/recovery counters through subsequent cycles and before-cleanup persistence audit. Backoff60/120/240s was not shortened. Terminal failure_code remains lease_lost under existing policy; it was not rewritten to manufacture a different category.

## K. No-resurrection proof

Two separate additional **completed**, not merely published, Beat/reconciliation cycles verified at approximately04:56:15 and04:56:20Z. Intent rows unchanged; no additional claim/hang/source/provider/publication for terminal fixture work; no additional recorded task start for the terminal tasks. Product processing/learning status, retryability and occurrence IDs also match terminal snapshots before cleanup. Prepared terminal had already remained failed while transcript waited its final backoff.

## L. Healthy-after-kills proof

Fresh healthy Video admitted after those cycles: transcript claim at04:56:23Z and preparation claim at04:56:25Z on replacement child492; legitimate grounded learning status ready by04:56:32Z. Parent383 remained viable; children492/585 provided capacity2. No manual Worker restart. Reconciler execution continued normally.

## M. Supabase/client lifecycle observations

Every claiming PID has its own client_created event, including replacements412/415/442/443/492/493/585. Canonical PID-owned Supabase proxy used; old thread-local smoke patch removed. Worker logs contain none of the checked closed/different-loop/closed-client/closed-pool errors. Qualification uses real V3 factories, repositories and hosted PostgreSQL RPCs; deterministic source/provider ports apply only to manifest-owned content, not live model semantic qualification.

## N. Journal/run-manifest behavior

Windows-backed private UUID manifest, append-only fsynced JSONL, separate durable controller/Worker/Beat/FastAPI and outer WSL logs. Final audit: 955 records, zero torn records; claim leases, fault observations, seven replacement observations, terminal4/3, two cycles, healthy completion and cleanup checkpoints persisted. WSL launcher exit0; Beat exit0, Worker exit0, FastAPI -15 from owned cleanup. No controller interruption during qualification. Later WSL boot/PID reuse after all actors stopped does not invalidate durable evidence.

## O. Fencing regression

Retained hosted transcript/preparation stale-success AND stale-failure denial remains valid. Fresh focused suite includes `test_v6b2c_content_claims.py`, actual Linux fork/client lifecycle, B2-04 retry-budget and B2-01 durable-dispatch tests. No fence/lease/CAS implementation or hosted RPC changed.

## P. Cleanup

Manifest-owned Videos, their occurrences/fixture-only nonce Concept and learner/Auth rows removed; learner session globally signed out before Auth deletion. No shared content deletion and no Redis purge. Controller stopped only owned Beat/FastAPI/Worker. Independent hosted audit: DB fixture0/Auth0/intents0/retry_due0/queued0/reserved0/unacked0/owned actors0; shared six-table fingerprints unchanged.

Two initial **audit-tool**, not live-gate, failures are disclosed: log parser incorrectly required `)` after PID; numeric-PID cleanup check mistook a later boot's unrelated bash/ps for old actors. Raw logs prove SIGKILL; boot/start-tick identities prove old actors absent. Parser and identity audit checks corrected and regression-tested; no hosted rerun, production hot-fix or unrelated process kill. Final independent audit PASS. Private logs/tokens remain Git-ignored; public artifacts omit credentials/raw tokens.

## Q. Focused regression

Final Linux lifecycle/fork-safety/B2-05/fencing/retry-budget/durable-dispatch/harness suite: **149 passed, 0 skipped, 3 warnings, 10.92s**, exit0, after cleanup and audit-tool corrections. Earlier147 result and pre-live Windows25 result are superseded, not added to final count.

## R. Full backend regression

Fresh final Linux: **1377 passed, 6 skipped, 18 warnings, 26.77s**, exit0. Six existing opt-in live semantic provider tests skipped; deprecation warnings Pydantic/multipart/anyio/gotrue/FastAPI. Earlier1375 run predates two audit regression tests and is not final. No production backend/client files were edited this round.

Whole-worktree `git diff --check` reports pre-existing whitespace/CRLF issues in unrelated dirty production/client files; they were not cleaned up. Round-owned Markdown/JSON consistency and all 27 requested report sections checked. Auto-review initially rejected canonical ADR acceptance for missing authority; the owner's explicit attachment section8 conditional acceptance was re-read and the same docs-only escalation was then approved. No permission bypass.

## S. B2-01 status

CLOSED — prior development evidence preserved.

## T. B2-02 status

CLOSED — prior development evidence preserved.

## U. A09 status

CLOSED — prior development evidence preserved.

## V. B2-04 status

CLOSED — prior development evidence preserved; exhaustion/no-resurrection interaction now also tested under hard kills.

## W. B2-05 status

CLOSED — development evidence only. Final invariant audit: actual Linux/prefork; retained P1/P2; actual hard termination and automatic replacements; retained all-slot reconciler recovery; real transcript/preparation recovery; no parent restart; retained both-stage fencing; finite4/3; no resurrection; healthy completion; PID-owned client health; exact cleanup; focused/full green. All 17 required items covered, without promoting this to exactly-once execution or production certification.

## X. ADR-013 status

ACCEPTED: Linux + Celery prefork, concurrency2, prefetch1, single Content queue, separate Beat, process-isolated hard timeout < lease; PostgreSQL durable recovery authority. Windows-native thread worker = NOT RELIABILITY QUALIFIED.

## Y. 6B-2F Phase 1 status

PASS — retained scoped earlier evidence plus newly completed remaining gates and independent cleanup/regression.

## Z. Async Reliability status

NOT COMPLETE. Phase 2 and remaining combined F01–F24/S01–S05 certification are NOT STARTED by this authorization.

## AA. Recommended next action

Resume Phase 2 of the existing 6B-2F combined certification matrix after separate owner authorization. Do not start automatically. No new implementation/reliability policy task is inferred.
