# AI cost ledger: PostgreSQL verification (M2.3a)

Runs the 13 database-only cases of the per-call AI cost ledger (`DB_ONLY_CASES` in
`backend/tests/platform/test_ai_cost_ledger.py`) against a real PostgreSQL. It calls no AI and wires nothing into
the application. Harness: `backend/scripts/platform/verify_ledger_pg_m2_3a.py`; disposable runtime:
`backend/scripts/platform/ledger_pg_runtime_m2_3a.sh`; migrations: `20261021130000_ai_cost_ledger_m2_3a.sql`, then `20261021140000_ai_cost_ledger_m2_3b.sql` (M2.3b: work key and the reporting read rule `v3.ai_cost_call_charges`).
Design: [M2_3_COST_CAPS_DESIGN](../product/M2_3_COST_CAPS_DESIGN.md).

Each run needs its own approval: the local run downloads packages, and the dev run writes to the development
database. Being written down here authorizes neither.

## Roles: who proves what

- **Business cases** use connections that run `set role service_role`. Each one then asserts
  `current_user = 'service_role'` and `is_superuser = off` before doing anything else.
- **The grant case** really connects as `anon` and as `authenticated`. Every function call and every table read
  must fail with 42501. A catalog check then confirms the privileges at object level: `has_function_privilege` and
  `has_table_privilege` for anon, authenticated and service_role, and `relrowsecurity` on both tables.
- **Superuser `postgres`** is used only on the local target, to bootstrap the cluster and apply the migration. It
  never proves an application right.
- **The observer connection** is a plain login connection, not the role connections above. It only calls
  `pg_blocking_pids` and `pg_cancel_backend`.

## Case modes

| Mode | Cases | What it means |
|---|---|---|
| no-write | `grants` | The case writes nothing. It also checks that anon and authenticated cannot read the M2.3b view. |
| rollback | `work_key_and_read_rule` | M2.3b: the work key is stored; a replay with another work key is DL102; an overdue, unsettled reservation is read through the view as its full reservation, and its raw row is NOT changed (no self-transition). |
| rollback | `overdue_paths`, `replay_after_expiry`, `late_overrun_locks`, `definite_error`, `expiry_between`, `non_finite` | One connection, one transaction, always rolled back. Expected errors run inside savepoints. A fresh connection then confirms none of the case's ids or scope keys exist. |
| commit | `scope_serializes`, `same_id_scoped`, `same_id_unscoped`, `ensure_twins`, `settle_vs_reserve`, `sweep_vs_settle` | The fixture is committed so that a second, independent connection can see it. These cases are not one rolled-back transaction: their rows exist until cleanup removes them. |

**How contention is made deterministic:**
1. Session A opens a transaction and takes the lock.
2. Session B starts in its own thread.
3. The run waits until `pg_blocking_pids(B)` contains A.
4. Only then does A commit or roll back.

If B never waits on A, the case fails with "contention not established". Free races start every thread on one
barrier. A free race fails on any 40P01, on any thread still running at the deadline, or on a broken invariant.

**Timeouts:**

| What | Limit |
|---|---|
| `lock_timeout` | 10 s |
| `statement_timeout` | 15 s |
| Waiting for B to block | 5 s |
| Barrier | 10 s |
| Thread join | 20 s, then `pg_cancel_backend` and the case fails |

Expiry is real time: a 1 s TTL followed by a 1.3 s sleep.

## Test data, manifest and cleanup

- **Marker:** every call row has provider `it-m23a-<run id>`. Scope keys are uuid5 values derived from that marker.
- **Manifest:** ids and keys are written to `it-m23a-<run id>.json` before each row is created. This is a
  write-ahead record. The file is ignored by git.
- **Cleanup** runs as service_role after every run, including a failed one:
  - it deletes call rows only where the provider is this run's marker and the id (or the scope) is in the manifest;
  - it then deletes scopes only where the scope key is in the manifest;
  - it never truncates and never touches rows from other runs.
- **Residue check:** after cleanup, these must all be 0:
  - rows with this run's marker or ids;
  - scopes with this run's keys;
  - total rows in both ledger tables.

  The run exits non-zero if any of them is not 0.
- **Crash recovery:**
  `python3 -I scripts/platform/verify_ledger_pg_m2_3a.py --target <t> ... --cleanup it-m23a-<run id>.json`.
  A manifest without a valid `it-m23a-` marker is refused.

## Local run (preferred)

**Environment:**
- WSL Ubuntu 24.04 with Python 3.12 and network access to the Ubuntu archive.
- No root, no `apt install`, no Docker.
- The runtime downloads and extracts these packages into `/tmp/deeplingo-m23a-pg.XXXXXX` (about 17.2 MB):

  | Package | Version | Size |
  |---|---|---|
  | `postgresql-16` | 16.15-0ubuntu0.24.04.1 | 15.6 MB |
  | `postgresql-client-16` | same | 1.3 MB |
  | `libpq5` | same | 0.15 MB |
  | `python3-psycopg2` | 2.9.9-1build1 | 0.13 MB |

- The cluster listens on a private UNIX socket only (port 55433, no TCP).

**Bootstrap.** The harness approximates Supabase:
- roles `anon`, `authenticated` and `service_role`, all NOLOGIN; `service_role` also has BYPASSRLS;
- a login role `authenticator` that is a member of all three;
- schemas `extensions` (with pgcrypto) and `v3`, with usage granted to the three roles.

Default privileges in `v3` are set to test both directions:
- **anon and authenticated:** deliberately permissive. Every new table and function is granted to them, so the
  migration's own revokes are what deny them.
- **service_role:** deliberately empty, and PUBLIC execute is revoked. service_role holds only what the migration
  grants explicitly, so a function or table the migration forgets to grant fails. A default that included
  service_role hid the missing helper grant of `61bdc9e`.

The test database is created as UTF8 and every connection sets `client_encoding=UTF8`. The migration is then
applied in one transaction as `postgres`.

**Commands**, run in WSL from `backend/`:

```bash
bash scripts/platform/ledger_pg_runtime_m2_3a.sh start
```

```bash
python3 -I scripts/platform/verify_ledger_pg_m2_3a.py --target local --runtime /tmp/deeplingo-m23a-pg.XXXXXX
```

```bash
bash scripts/platform/ledger_pg_runtime_m2_3a.sh stop /tmp/deeplingo-m23a-pg.XXXXXX
```

`stop` removes exactly that validated directory. Results go to `it-m23a-<run id>-results.json`. Use `--cases a,b`
to run a subset.

Started from Windows Git Bash, `wsl -e bash ... stop /tmp/...` has its path rewritten to a Windows path, and the
guard refuses it. Prefix the command with `MSYS_NO_PATHCONV=1`, or run it from a WSL shell.

**Negative control (local only).** `--migration <file>` replaces the M2.3a file only (M2.3b is always applied after it), to prove the harness fails on a known-bad version. Against the pre-fix migration of `61bdc9e`, 5 cases fail:
- `overdue_paths`, `late_overrun_locks`, `expiry_between` and `sweep_vs_settle` fail with 42501
  `permission denied for function expire_ai_cost_call`;
- `replay_after_expiry` fails because the replay was answered `reserved`.

## Expected results

Each line prints `PASS <mode> <id> <seconds>`, followed by
`14/14 passed; cleanup clean=True residue={... all 0}`. Exit code 0. Local run on 2026-10-21 (PostgreSQL 16.15, both migrations, run `20261021T105910Z-24d590`): 14/14 passed, cleanup clean. Rerun on 766cbc4 (run `20261021T110953Z-910820`, same bootstrap): 14/14 passed, cleanup clean. Development has not been touched.

| Case | Expected |
|---|---|
| `grants` | 42501 for anon and authenticated on all 5 functions and both tables. Catalog: no privilege for anon or authenticated, all for service_role, RLS on. |
| `overdue_paths` | As service_role, settle, release and the sweep of overdue reservations all succeed. All three rows end `expired` with charged = reserved; settle keeps `late_actual_usd`. |
| `replay_after_expiry` | Replaying the id answers `expired` (twice), never `reserved`. One row; scope spend 0.1. |
| `late_overrun_locks` | A late 0.5 on a 0.1 reservation: charged stays 0.1, `late_actual_usd` 0.5, `bound_violation`, scope locked with `bound_violation`. The next reserve gets DL103 and leaves no row. |
| `definite_error` | 22023 for cap 0, TTL 0, amount −1 and an unknown settle id. No scope or call row is left. |
| `expiry_between` | Settling after `expires_at` gives `expired`, `actual_usd` null, `late_actual_usd` 0.05, charged 0.1, no violation, scope not locked. A second value only sets `settle_conflict`. |
| `non_finite` | NaN, Infinity and −Infinity are refused with 22023 by ensure (cap) and reserve (amount). On settle they become an unknown cost: `settled`, `actual_usd` null, charged = reservation, no error, because a delivered result is never failed. Release and expire take no numeric argument. |
| `scope_serializes` | B waits on A's scope lock and is then refused with DL101. In the free race (eight reservations of 0.3 on a 1.0 cap), exactly 3 are reserved and 5 refused; spend ≤ 1.0. |
| `same_id_scoped` | B waits. Same payload: the same id comes back `reserved`. Other payload: DL102. One row each; spend 0.4. |
| `same_id_unscoped` | B waits on the uncommitted insert. If A commits: same answer, or DL102 for another payload. If A rolls back: B inserts its own row. Always exactly one row. |
| `ensure_twins` | B waits. One scope row, with the first cap (1.0) returned to both. |
| `settle_vs_reserve` | Settle waits behind a reserve and reserve waits behind a settle, with no 40P01. A free race of 3 settles, 3 releases and 6 reserves all succeed; spend ≤ cap. |
| `sweep_vs_settle` | Sweep first: settle waits and finds `expired`, charged = reserved, late cost kept. Settle first: the sweep waits, re-checks after the lock and leaves the row `settled`, charged 0.05. |

## Development run (prepared, not authorized)

Operational package for owner approval and exact execution steps: [m2_3a_dev_approval_package.md](m2_3a_dev_approval_package.md).

**Prerequisites**, each with its own owner approval:
1. The migration has been checked inside a rolled-back transaction on dev, then applied (as was done for A26).
2. This run is approved.

The harness never applies the migration. If any of the 5 functions is missing, it refuses.

**Environment**, in WSL:
- `DEEPLINGO_LEDGER_PG_DSN`: a direct connection or the session pooler (port 5432) as `postgres`. The transaction
  pooler (6543) is refused because it cannot hold a session role.
- `DEEPLINGO_IT_PROJECT_REF=sqlcckgdfxyrepqawahn`: the DSN must name this project ref.
- psycopg2 comes from an extracted runtime, through `--driver-path`.

**Command:**

```bash
python3 -I scripts/platform/verify_ledger_pg_m2_3a.py --target dev --confirm-dev --driver-path /tmp/deeplingo-m23a-pg.XXXXXX/runtime/usr/lib/python3/dist-packages
```

**Refusals.** The harness refuses to run when:
- the ledger tables already hold any row at start, because the expiry sweep is global;
- any role connection is not exactly its role, or is a superuser.

**Expectations:**
- the same 13 PASS lines and a clean residue;
- the ledger tables back to 0 rows;
- the rollback cases never commit;
- the commit cases' rows exist only between their creation and cleanup.

**What dev adds over local:** the real Supabase roles and memberships, the real grants on v3 (including Supabase's
own default privileges) and the real pgcrypto placement.

## Limits

- The local bootstrap approximates Supabase. It does not prove Supabase's actual role configuration; the dev run
  does.
- Deadlocks are detected by PostgreSQL's default `deadlock_timeout`; the harness cannot lower it without superuser.
- In a free race the interleaving is not deterministic. The deterministic proofs are the hold-and-wait cases.
- The run needs empty ledger tables, so it cannot run on a database where the ledger is in use.
