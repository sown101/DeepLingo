# M2.3c failure codes: local PostgreSQL check (2026-10-21)

Checks the draft migration `20261021150000_ai_budget_failure_codes_m2_3c.sql` on a disposable PostgreSQL 16.15 cluster
in WSL (socket only, removed after the run). Runner: `backend/scripts/platform/verify_content_failure_pg_m2_3c.py`.
Full machine-readable report: `m23c-failure-codes-pg-local-run.json` (replay list, every case, residue, counts).
Development was not touched and the migration is not applied anywhere.

Result: **19 of 19 cases PASS; 73 of 73 replayed migrations applied; residue after every case: 0.**

## What was replayed

73 migrations, in filename order, from the repository, up to and including the M2.3c draft. Each file ran as the
repository wrote it, using its own begin/commit.

Not replayed, on purpose:

| Migration | Reason |
|---|---|
| `20260920155040_v5l1_supabase_security_hardening.sql` | Alters `public.language_config`, a legacy table from a baseline that is not in this repository (see `docs/runbooks/supabase-security-and-migration-ledger.md`). The check is therefore a partial rehearsal of the v3 chain, not a full one. |
| `20261001041627_content_retry_policy_v6b2e.sql` | "Reviewed but failed", replaced by `20261001115831_..._corrective.sql`, which says never replay both. The original does not parse on PostgreSQL 16 (`IF` conditions embed `CASE ... THEN`); the corrective parenthesises exactly these lines. Not investigated further, per the review scope; see the note below. |
| `20261021130000_ai_cost_ledger_m2_3a.sql`, `20261021140000_ai_cost_ledger_m2_3b.sql` | Ledger drafts. The failure RPC does not use them; they have their own checks. |

Local stand-ins, not Supabase: a minimal `auth` schema (`auth.users`, `auth.uid()`) and the roles `anon`,
`authenticated`, `service_role`, `authenticator`, because the v3 migrations reference Supabase's `auth` schema.

## Cases

Every case runs in one transaction. Fixtures are created as the owner; the RPC is called as `service_role`, or as
`anon` / `authenticated` to check real denial. The case passes only if its assertions hold **and** the table counts after
the rollback equal the baseline taken before any case. Residue is a failure, not a note.

Video stage (10):

| Case | Expected |
|---|---|
| permanent `budget_exhausted` | video `failed`, intent `failed`, no retry |
| transient `budget_unavailable`, explicit retry | returns `pending`, retry scheduled, video `not_started` |
| permanent `configuration_error` | video `failed` |
| permanent with explicit retry | refused, 22023 |
| unknown code `budget_bogus` | refused, 22023 |
| expired lease | refused, `DL001`; nothing recorded |
| wrong token | refused, `DL001` |
| wrong epoch | refused, `DL001` |
| retries exhausted (epoch 3, transient) | video `failed` |
| table constraint | accepts `budget_exhausted`, refuses `budget_bogus` (23514) |

Region stage (6):

| Case | Expected |
|---|---|
| permanent `budget_exhausted` | intent `failed`; region `failed`, failure code `preparation_failed`, not retryable |
| transient `budget_unavailable`, explicit retry | intent `pending` with a retry scheduled; region `pending`, no failure code, `retryable` false |
| retries exhausted (epoch 3, transient) | intent `failed`, no retry; region `failed`, `retryable` true |
| expired lease | refused, `DL001`; region still `processing` |
| wrong token | refused, `DL001`; region still `processing` |
| permanent with explicit retry | refused, 22023 |

`retryable` on a region means "retry by hand after a terminal failure". While the intent holds a scheduled retry it is
false; that is the RPC's behaviour and the case asserts it.

Grants (3): `grants_keep_the_rpc_service_role_only` checks `has_function_privilege` (`anon=false, authenticated=false, service_role=true`); `anon` and `authenticated` calling the RPC are refused with 42501 (real denial, not only the catalog check);
`service_role` can execute it.

## Limits

- Retry timing is checked only as "a retry is scheduled", not its delay.
- Fixtures are minimal: one transcript and one segment per region. The RPC does not read more.
- The migration runs on a partial v3 chain (see above), not on the full repository history or on Supabase.
- Development was not read. Whether it applied the original `20261001041627` as written is not established here; the
  repository file does not parse on PostgreSQL 16, which is evidence about the file only. Before preparing the M2.3c dev
  package, compare the live RPC and constraint definitions (read-only) with the base they replace, and stop on any
  difference.
