# 6B-2E-C — Corrective Migration Compile & Requalification (2026-10-01)

## A. Verdict

**READY FOR HOSTED RE-APPLY**, not PASS or deployed. Real isolated PostgreSQL
compile/behavior/race proof and Python regression green. New exact-artifact owner
authorization required. [Machine-readable PostgreSQL evidence](content-retry-corrective-postgres-v6b2e.json).

## B. Original failure

Reviewed 20261001041627_content_retry_policy_v6b2e.sql failed hosted compile with
SQLSTATE 42601 in claim_leased_content_work. Original SHA256
81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e preserved byte-for-byte.
Prior [failed apply and full rollback report](content-retry-policy-live-report-v6b2e.md)
remains historical evidence; no partial effects assumed.

## C. Exact SQL root cause

PL/pgSQL reads an IF expression until the first THEN at parenthesis depth zero.
The unparenthesized SQL CASE therefore terminates expression collection at the
CASE arm's THEN. SQL receives an incomplete CASE and raises 42601, not a missing
END IF/END CASE, semicolon, RETURN QUERY, exception block or function delimiter.
[PostgreSQL 17 parser source](https://github.com/postgres/postgres/blob/REL_17_STABLE/src/pl/plpgsql/src/pl_gram.y)
shows expr_until_then/read_sql_construct and parenlevel termination.

Real minimal reproduction, plus original full-file failure reproduced on PostgreSQL:

```sql
-- FAILS 42601
DO $$ BEGIN IF 1 >= CASE WHEN true THEN 4 ELSE 3 END THEN NULL; END IF; END $$;
-- COMPILES
DO $$ BEGIN IF 1 >= (CASE WHEN true THEN 4 ELSE 3 END) THEN NULL; END IF; END $$;
```

Parenthesize the CASE in exactly three existing guards: claim, lease recovery and
failure scheduling. All five function bodies otherwise byte-equivalent after this
substitution, proven by an offline contract test. No whole-function rewrite.

## D. Why local tests missed it

Prior Python tests used injected persistence/models and SQL text assertions, never
invoked the PL/pgSQL compiler. They confirmed intended policy, not executable SQL.
The opt-in real PostgreSQL runner now negatively compiles the historical file and
positively compiles/executes the corrective. It is separate from normal quota-free tests.

## E. Corrective migration filename

[20261001115831_content_retry_policy_v6b2e_corrective.sql](../../../supabase/migrations/20261001115831_content_retry_policy_v6b2e_corrective.sql).
Filename uses actual 2026-10-01 11:58:31 Asia/Saigon clock and orders after existing
2D source timestamp. Supabase CLI unavailable; repository forward-only timestamp
fallback used, no CLI/toolchain installed. Original failed artifact remains in place.
It is HISTORICAL/INELIGIBLE for execution: apply ONLY the newly approved exact file,
never both or an unfiltered migration-directory replay/db push.

## F. Corrective migration SHA256

`2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7`.
This is the FINAL reviewed candidate hash; no migration modification after this
report. Compile evidence records the same hash. Earlier draft hashes are superseded.

## G. Intended schema delta

Self-contained against rolled-back pre-2E state: four nullable failure_class,
failure_code, last_error_at, next_retry_at fields; metadata CHECK; claim/recovery/
admission replacements; new fenced failure RPC; old failure writer trap/revocation.
All original grants and budget/admission semantics unchanged. No historical rewrite,
new index, provider/prompt/assessment/review or A09 mutation.

Explicit preconditions reject missing representative 2B/2C/2D structures or existing
2E fields/RPC with 55000; original no-running cutover guard remains 23514. No broad
IF EXISTS/IF NOT EXISTS repair. Real missing-2D and repeat-apply guards fail 55000
without silently adding/resetting state. Hosted histories/bodies still require preflight.

## H. Corrected function semantics

Same total claim budgets 4 transcript/3 preparation; exhausted work terminal/no claim.
New token/monotonic epoch, DB-clock lease, Video→intent lock order retained.
Transient failure retains intent/generation and durable delay; pending/dispatched
due-time checks retained. Permanent/unknown terminal, explicit eligible retry uses
existing fresh-generation admission. No Celery counter authority introduced.

## I. Real PostgreSQL compile proof

**PASS, PostgreSQL 16.15 Ubuntu 16.15-0ubuntu0.24.04.1, x86_64.** Task-owned WSL
UNIX socket cluster; no TCP listener or backend credentials. Docker daemon unavailable;
Ubuntu packages unpacked into /tmp rather than system-wide installation.

Fixture: representative base Videos/Library/Activity row type and roles; actual full
2B migration, exact relevant 2C ownership DDL/claim/recovery/old failure body, and
actual 2D materialization function body. Not full Supabase baseline, JWT/Auth, Data
API, intermediate-content effects or A09 certification. The five corrective functions
create successfully; pg_proc argument names/defaults/return types, five existing
indexes, constraints and RLS inspected. Failure/recovery/admission bodies executed
to catch deferred statement planning errors beyond CREATE FUNCTION compilation.
PostgreSQL 16 proof does not assert exact hosted PostgreSQL 17 vendor qualification;
hosted gate remains separate. Original full-file and reduced repro both fail 42601.

Reproduction commands:

```text
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/isolated_pg_runtime_v6b2e_corrective.sh
wsl -d Ubuntu -- python3 /mnt/d/DeepLingo/backend/scripts/compile_content_retry_policy_v6b2e_corrective.py --runtime <TASK_DIRECTORY>
```

The runner is opt-in and refuses anything outside its task-owned private socket.

## J. Claim-budget behavior proof

For BOTH stages: epoch 0→1 allowed, budget−1→budget last allowed, budget→refused
and terminal failed; repeat running/failed/completed claim refused. No overconsumption.
Actual transient failure at final allowed claim terminalizes; permanent/unknown
bodies terminalize on both stages. Natural isolated one-second lease expiry executes
both recover-pending and exhausted-recover-terminal branches. No hosted timestamps edited.

## K. Retry-due behavior proof

Future next_retry_at refuses BOTH pending/dispatched at epoch 0. Isolated fixture
due setup allows claim, same generation. Actual failure commits 60-second due delay,
same UUID/generation/epoch and cleared token; immediate claim refused. No Beat,
restart-survival or real-time hosted retry completion claimed by these SQL tests.

## L. Concurrency proof

Two independent psql connections, synchronized launch and 0.5s transaction lock hold:
exactly one same-intent winner, durable epoch 1, valid token. Old owner failure
after requeue returns DL001. Race IDs/lock-hold evidence in JSON; claim tokens not retained.

## M. Admission-cap PostgreSQL proof

Real service-role admissions below cap accept. With exactly 49 active, two independent
transactions contend for last slot: one success, one DL002; active count 50; rejected
Library/intent rows 0. Reuse at cap allowed; terminal intent releases capacity and
previously rejected admission succeeds. Pending/dispatched/running count only.
This is SQL/RPC cap proof, NOT actual hosted HTTP 503 or Redis/worker qualification.

## N. Security/grant inspection

All five functions INVOKER with empty search_path; anon/authenticated EXECUTE false.
Service EXECUTE true for four current functions, false for old failure writer.
Actual isolated anon/authenticated new-RPC calls and service old-writer call return
42501; schema USAGE granted so denials exercise function privilege, not missing schema.
Local roles/RLS flag do not certify Supabase Auth/RLS/Data API; hosted role gate pending.
Supabase skills informed private grants and short lock transactions, not ad-hoc
hosted schema iteration or runtime/tooling dependencies.

## O. Application/RPC compatibility

Repository argument names and return contracts unchanged: admit(user/video/action/
library), claim(intent/preparation_version/lease), recover(limit), failure(current
intent/token/epoch/class/code/explicit_retry). Returns jsonb/jsonb/integer/text;
states pending/failed, DL002 overload and DL001 stale mapping preserved. Current
2E adapter tests plus actual pg_proc catalog and JSON claim/admission readback agree.
No provider schema weakening or silent error mapping change.

## P. Production code changes

NONE this corrective round. Only new SQL artifact, proof scripts/fixture, offline
tests and docs. Existing policy test now inspects corrective instead of failed artifact.

## Q. Database hosted changes

NONE. One read-only verification this round: zero 2E histories/new columns/new RPC,
zero intents; old four RPC MD5s and six shared-content/Activity MD5s identical to
prior rollback evidence. No hosted apply, fixture, Redis operation or service startup.
The only real SQL mutation was inside the disposable local cluster.

## R. Files created

Corrective migration; scripts/isolated_pg_runtime_v6b2e_corrective.sh;
scripts/compile_content_retry_policy_v6b2e_corrective.py;
scripts/fixtures/content_retry_prerequisites_v6b2e_corrective.sql;
test/test_v6b2e_corrective_migration.py; this report; PostgreSQL evidence JSON;
hosted-read-only/cleanup verification JSON.

## S. Files modified

test/test_v6b2e_content_retry_policy.py (artifact pointer only); read-only preflight
history query (includes corrective name); 2E report/runbook;
canonical reliability/audit and proposed ADR-012 status notes. Prior user work preserved.
Original reviewed migration unchanged. No dependencies or client changes.

## T. Focused regression

**212 passed, 16 warnings, 4.90s**: corrective artifact, 2E policy, 2B intents,
2C claims, 2D CAS, V3 auth and legacy-authority suites. Four new corrective tests.
One initial new-test import-path failure fixed; final focused run green. Real proof
also caught a draft delimiter typo and harness NULL/expiry setup issues before final
candidate qualification; none were hosted attempts or policy weakening.

## U. Full backend regression

Fresh `venv/Scripts/python.exe -m pytest test -q -rs`:
**1298 passed, 6 skipped, 16 warnings, 10.50s**. Six opt-in semantic-provider skips;
existing Pydantic/gotrue/FastAPI warnings and separate pytest async-scope deprecation.
No Flutter/React change; no client regression claimed.

## V. B2-01 status

CLOSED on prior authorized development evidence; original admission/delivery semantics retained.

## W. B2-02 status

CLOSED on prior development evidence; isolated current-claim race/stale/recovery checks pass.
No new hosted deployment certification.

## X. A09 status

CLOSED on prior development evidence; no A09 modification; focused regression included.

## Y. B2-04 status

OPEN. Real hosted retry/restart/exhaustion/poison/broker/worker/admission/security
and cleanup gates still required; isolated proof does not close this debt.

## Z. ADR-012 status

PROPOSED. Corrective local proof recorded, no hosted acceptance/deployment claim.

## AA. Recommended next action

Owner reviews/authorizes exact new filename/hash ONLY development sqlcckgdfxyrepqawahn,
then resume existing 6B-2E live gates after fresh project/schema/broker/quiet-cutover
preflight. Do not execute original failed artifact or both migrations; do not use
unfiltered db push. No blind purge or schema hotfix. **Do NOT begin 6B-2F.**

## Disposable runtime cleanup

Only cluster /tmp/deeplingo-2ec-pg.o18bk8 was stopped with pg_ctl, then validated
task directory removed. Three task-created downloaded .deb files in backend removed;
can be downloaded again. No shared service/process or content removed, no system-wide
PostgreSQL install. Retained source proof scripts and redacted evidence only.
