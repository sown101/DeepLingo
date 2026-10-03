# 6B-2E — authorized hosted attempt: BLOCKED (2026-10-01)

## Outcome

**BLOCKED: reviewed migration failed PostgreSQL compilation.** Exactly one unchanged
apply attempt, ONLY development `sqlcckgdfxyrepqawahn`, with owner-authorized source
SHA256 `81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e`.
No ad-hoc SQL, retry apply, corrective migration or production-code edit afterward.
No fixture provisioning, API/Worker/Beat startup, queue purge or process termination.

[Exact error, preflight and rollback/fingerprint evidence](content-retry-policy-live-blocked-v6b2e.json).
[A–AU implementation report](content-retry-policy-report-v6b2e.md) and
[planned cutover/proof/cleanup runbook](content-retry-policy-runbook-v6b2e.md).

## Preflight evidence

- Owner authorized exact file/hash and development-only hosted gate in this turn.
- Project ref/id sqlcckgdfxyrepqawahn; ACTIVE_HEALTHY, PostgreSQL 17.6.1.063.
  Local settings assert ENVIRONMENT=development and matching Supabase hostname.
- Prerequisites: 2B history 20260930023920; 2C 20260930045104; 2D 20261001033203.
  2E absent; local source hash matched before/after attempt. No other local migration
  writes these new retry fields. Existing signatures/constraints/indexes/RLS matched.
- Hosted isolation READ COMMITTED, 0 work intents, 0 active/running, 0 unfenced
  processing Videos. Invoker/empty search paths and service-only RPC grants verified.
- Real Redis PING succeeded; full endpoint SHA256 a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe
  matched prior development 2B/2C evidence. No credentials emitted.
- Celery ping/active/reserved/scheduled returned null (no responding workers,
  NOT proof that inspect returned empty task arrays). Independent queue/unacked
  inspection returned empty; elevated OS inventory found no Python/Celery processes.
  Temporary brpop clients were the inspection tool itself. No existing actor killed.
- All shared-content and historical activity full-row fingerprints captured before
  mutation, with pedagogical table counts. No drain/cutover service action needed.

## Exact migration failure and diagnosis

MCP apply_migration name `content_retry_policy_v6b2e` returned isError=true:

```text
Failed to apply database migration: ERROR:  42601: syntax error at end of input
```

Returned QUERY is the body of `v3.claim_leased_content_work`. Its first budget guard
in source line 42 is:

```sql
if i.claim_epoch >= case when i.stage = 'transcript' then 4 else 3 end then
```

Likely cause: unparenthesized SQL CASE inside PL/pgSQL IF parsing; the identical
construction occurs at recovery line 93 and failure-policy line 248. This diagnosis
is an inference from the returned compiler query, not a validated replacement.
Static Python/source tests did not compile PL/pgSQL and therefore missed it.
No live diagnostic DDL or edited migration was attempted. A separately reviewed
corrective artifact plus real PostgreSQL compile regression is needed before retry.
The original reviewed file remains byte-for-byte unchanged.

## Read-only rollback verification

- 2E migration history count **0**.
- New failure_class/failure_code/last_error_at/next_retry_at columns **0**.
- New record_content_work_failure RPC **absent**; metadata CHECK **absent**.
- Hosted intent count **0**.
- Existing RPC full-definition MD5 unchanged:

| Function | Before = after |
|---|---|
| admit_video_content_work | 4b3f1292b0d4b62dd29f2c93c47280ae |
| claim_leased_content_work | af480c564275b0d95a2204d5203188ed |
| recover_expired_content_work | a9835c500fdd38791a621b6e44d42cc9 |
| fail_claimed_content_work | 6d7fecff990cd0404ab1bf9d37c480a4 |

Old failure writer remains service-executable because migration did NOT deploy;
this is existing 2C behavior, not a passed 2E revocation gate. Do not launch new
production workers against this schema.

Shared baseline before = after:

| Table | Rows | Full-row MD5 |
|---|---:|---|
| Videos | 4 | 4f1374c272080b36821f746eca852996 |
| Transcripts | 4 | 2e5e1233cf5705dd2f1708788304a84c |
| Segments | 504 | 2d361099efe5a9e68d8c1c0739457bcc |
| Concepts | 28 | b02ebd2769fd571f63e2889e8937bac1 |
| LearningObjects | 28 | 40342487805d931016aa160505f350b5 |
| Activities | 8 | 3fb730beb4d28c1720784e0265ca6f04 |

Attempts/Assessments/AssessmentApplications/ReviewStates/ReviewEvents: **4 each**,
before and after. Counts are not a claim of full-row hashes for those five tables.

## Proof and cleanup status

Transient, Worker/Beat restart, permanent/unknown, exhaustion, explicit generation,
worker death, broker loss, poison/healthy concurrency, live routing/concurrency,
last-slot admission race, released-slot admission, actual 503 and role calls:
**NOT RUN**, because user required stopping when migration fails.
Fixtures created **0**; proof PIDs created **0**; cleanup deletion **none needed**.
Shared content was neither edited nor deleted; no queue was purged.

## Fresh regression after failed apply

Focused command included 2E policy, 2C claims, 2B intents, 2D CAS, V3 auth and
legacy-authority suites: **208 passed, 16 warnings, 4.90s**.

`venv/Scripts/python.exe -m pytest test -q -rs`:
**1294 passed, 6 skipped, 16 warnings, 10.47s**. Six skips are opt-in semantic-provider
tests (three cases each at lines 26/58). Existing Pydantic/gotrue/FastAPI warnings
and separate pytest async-scope deprecation remain. These green Python tests do
NOT supersede the failed real PostgreSQL compile gate. No frontend code changed.

## Closure and next action

B2-01/B2-02/A09 retain prior development CLOSED status; unchanged hashes/counts
support no deployment regression from this failed transaction, not new 2E proof.
**B2-04 OPEN; ADR-012 PROPOSED; 6B-2E BLOCKED.** Supabase skills guided narrow
privilege/transaction verification; no ad-hoc schema iteration or installation.
Prepare/review a separate corrective migration with PostgreSQL compile coverage,
then obtain authorization for its exact artifact/hash before another hosted apply.
**Do not begin 6B-2F.**
