# 6B-2E corrective hosted live gate — BLOCKED (2026-10-01)

## Verdict and scope

**BLOCKED. B2-04 OPEN. ADR-012 remains PROPOSED.** B2-01/B2-02/A09 retain
their prior development-only CLOSED status. No 6B-2F was started. No production
policy/code hotfix, timeout increase, migration rewrite, other-project mutation,
queue purge or shared-content deletion was performed.

The owner authorized only development `sqlcckgdfxyrepqawahn` and the corrective
artifact SHA256 `2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7`.
The source file hash still matches after execution. Supabase skills informed
least-privilege role verification and short-transaction review; root governance
requires migrations, so advisory ad-hoc schema iteration was not used.

## Migration: applied, not replayable

Applied only `20261001115831_content_retry_policy_v6b2e_corrective.sql`, unchanged,
through the migration API. Hosted history name `content_retry_policy_v6b2e_corrective`,
**version `20261001053159`** (host-generated version, not source filename timestamp).
The failed `20261001041627_content_retry_policy_v6b2e.sql` was NOT replayed and
has no history entry. Do not re-apply either file to resume proofs.

Preflight matched development config/ref, reviewed SHA, absent old/corrective
history, rolled-back schema/RPC hashes, intact 2B/2C/2D prerequisites, zero active
intents/unfenced processing, intended Redis fingerprint and no responding workers.
No fixture mutation occurred before apply. See [preflight](2e_reapply_preflight.json)
and [apply receipt](2e_reapply_apply.json).

Post-apply four nullable retry fields, metadata CHECK, existing uniqueness/lease
constraints and five indexes match. RLS retained. Current RPCs are INVOKER with
empty search_path, no anon/authenticated execute and service-only current writers.
Old failure RPC execute is revoked even for service_role. Function definition MD5:

| Function | MD5 |
|---|---|
| admit_video_content_work | 5bffa2122d5e38ca1ffa93676af0c18e |
| claim_leased_content_work | 99ebe2d596f07de943d903d93690c743 |
| recover_expired_content_work | c90e1fbd68b7c6394e9f4a0452bf4fc0 |
| record_content_work_failure | 67e269e6a357c8dd1b84239ba0969007 |
| fail_claimed_content_work (revoked trap) | e737e82e7198eef85f0e62567d2927a4 |

[Schema/grant/function evidence](2e_deployed_verification.json).

## Interruption and resume

Manifest nonce `fd2c19bd3018fd57`: 61 exclusively created Videos, two temporary
learners, deterministic source/provider ports only in proof-owned process composition.
No external AI qualification is claimed. Real FastAPI, JWT, hosted PostgreSQL,
Redis, Celery worker and unchanged 60-second Beat schedule were used.

Initial run reached/passed cap assertions (202 vs 503, 50 active, loser no partial
membership/intent, reuse and capacity release), but the conversation interruption
terminated processes before its final persistence audit/checkpoint. Its event
timeline is retained; it is NOT substituted for a complete current cap certificate.

Resume independently found the same durable transient transcript intent
`baaf3924-df0e-473d-b689-a439a4a6370e`, generation 1, epoch 1, pending, safe
`transient_timeout`, next_retry_at `2026-10-01T05:50:57.513345+00:00`.
Redis queued/unacked inventory was empty before resume; no workers responded.
Restarted Worker/Beat automatically published the existing intent. It completed
at epoch 2, generation 1, followed by one completed preparation intent
`4e6d49fc-724a-445e-96dc-05da5f8fc30d` at epoch 1 and one LearningObject.
No direct due timestamp edits, manual retry reset or replacement transcript intent.

Hosted actual roles PASS: anon RPC/table writes 401/42501; authenticated RPC/table
writes 403/42501; service-role old failure writer denied 42501. Catalog grants
were not used as a substitute for these actual Data API requests.

## First resumed failure — stop here

At repeated cap setup, authenticated POST
`http://127.0.0.1:18225/api/v1/v3/learner/me/library/videos` during cap filling did
not return response headers within the existing **40-second read timeout**.
`httpx.ReadTimeout` propagated from `proof -> api -> HTTP transport read`.
The last observed publication is cap9; the audit contains cap0..cap9 intents at
pending/epoch0 and no cap10 intent. The exact failing loop iteration was not
checkpointed, so cap9 vs cap10 is not established.
This does NOT prove the underlying cause or that every possible admission effect
was absent at timeout. It was treated as an unknown outcome, stopped, audited and
cleaned rather than blindly repeated. No simultaneous final-slot race ran in resume.

The controller saved BLOCKED before cleanup. The separate not-yet-due duplicate
receipt probe was stopped before its target existed; it did not publish a receipt.
No remaining live gates were started after failure, and no production changes
were made to force a pass.

NOT QUALIFIED in this resumed run: complete cap race/audit; preparation transient;
4/3 claim exhaustion/no resurrection; permanent/unknown/malformed terminal;
explicit new generation/history; poison/healthy; due broker-loss recovery; death
during retry/fencing; full metadata matrix; actual final worker topology certificate.
Interrupted transcript retry survival and hosted role results above are narrower
proofs, not certification of that whole matrix.

## Persistence audit and cleanup

[Redacted live evidence](content-retry-live-v6b2e.json) includes all process/event
IDs, interrupted/resumed durable snapshots and all 61 Video snapshots BEFORE cleanup.
Claim tokens are fingerprints, credentials stay in memory, raw provider error
bodies and learner responses are not evidence. Only manifest content/users were
removed; the exclusively created Concept was deleted only after zero references.
Temporary auth sessions were logged out before user deletion. Only owned actors
and the two auxiliary proof/inspection processes were stopped.

Independent hosted checks: **fixture Videos 0, all intents 0, fixture Auth users 0**.
Historical Attempts/Assessments/Applications/ReviewStates/ReviewEvents remain 4 each.
[DB cleanup evidence](content-retry-hosted-cleanup-v6b2e.json).
Independent final verification also found zero fixture profiles, memberships and
Auth sessions, only the corrective migration history entry, and no Python proof
processes remaining. [Final verification](content-retry-final-verification-v6b2e.json).
All six full-row shared fingerprints match preflight, including 504 segments and
8 activities. [Fingerprint evidence](content-retry-shared-fingerprints-v6b2e.json).

**Broker cleanup inventory is NOT verified after cleanup.** Read-only Celery
inspection did not complete and was stopped. A bounded direct Redis check then
failed at **PING with redis.exceptions.TimeoutError, socket/connect timeouts 5s**.
No DNS/TLS/auth-specific error was returned and no more specific cause is proven.
Queued/unacked counts are **unknown, not zero**. No purge, receipt restoration,
queue removal or broker architecture change occurred.
[Exact broker result](content-retry-broker-cleanup-v6b2e.json).

## Fresh regression after DB cleanup

- 2E policy/corrective + 2B durable dispatch + 2C claims + 2D CAS + auth/legacy
  authority/Supabase security: **216 passed, 16 warnings, 6.21s**.
- `venv/Scripts/python.exe -m pytest test -q`: **1298 passed, 6 skipped,
  16 warnings, 12.66s**.
- Existing warnings: unset pytest-asyncio loop scope, deprecated Pydantic class
  config, gotrue and FastAPI on_event. Skipped live tests are not live proof.
- No Flutter/React production changes; no frontend regression claimed.

## Next authorized decision

Diagnose the API admission read timeout and restore verified development broker
reachability, then obtain direction to resume uncompleted 2E proofs and broker
residue verification. Migration is already installed; do not replay it.
**Not ready for 6B-2F.** B2-04 stays OPEN and ADR-012 must not be ACCEPTED.
