# M2.3c failure codes: local PostgreSQL check (2026-10-21)

Checks the draft migration `20261021150000_ai_budget_failure_codes_m2_3c.sql` on a disposable PostgreSQL 16.15 cluster
in WSL (socket only, removed after the run). Runner: `backend/scripts/platform/verify_content_failure_pg_m2_3c.py`.
Development was not touched and the migration is not applied anywhere.

## What was replayed

73 migrations, in filename order, from the repository, up to and including the M2.3c draft. Each file ran as the
repository wrote it, using its own begin/commit.

Not replayed, on purpose:

| Migration | Reason |
|---|---|
| `20260920155040_v5l1_supabase_security_hardening.sql` | Alters `public.language_config`, a legacy table from a baseline that is not in this repository (see `docs/runbooks/supabase-security-and-migration-ledger.md`). The check is therefore a partial rehearsal of the v3 chain, not a full one. |
| `20261001041627_content_retry_policy_v6b2e.sql` | "Reviewed but failed", replaced by `20261001115831_..._corrective.sql`. The corrective file says never replay both. The original does not parse on PostgreSQL 16: `IF` conditions embed `CASE ... THEN`, which PL/pgSQL reads up to the first `THEN`. The corrective parenthesises exactly these lines. |
| `20261021130000_ai_cost_ledger_m2_3a.sql`, `20261021140000_ai_cost_ledger_m2_3b.sql` | Ledger drafts. The failure RPC does not use them; they have their own checks. |

Local stand-ins, not Supabase: a minimal `auth` schema (`auth.users`, `auth.uid()`) and the database roles
`anon`, `authenticated`, `service_role`, `authenticator`. These are needed because the v3 migrations reference Supabase's
`auth` schema.

## Results

All 10 cases PASS. Each runs in one transaction that is always rolled back; afterwards no `m23c` video and no work
intent remain (`rows_left_after_rollback`: 0 in every case).

| Case | Expected | Observed |
|---|---|---|
| permanent `budget_exhausted` | video `failed`, intent `failed`, no retry | PASS |
| transient `budget_unavailable`, explicit retry | returns `pending`, retry scheduled, video `not_started` (retry due, not failed) | PASS |
| permanent `configuration_error` | video `failed` | PASS |
| permanent with explicit retry | refused, SQLSTATE 22023 | PASS |
| unknown code `budget_bogus` | refused, SQLSTATE 22023 | PASS |
| expired lease | refused, `DL001` ownership lost; nothing recorded | PASS |
| wrong token | refused, `DL001`; nothing recorded | PASS |
| wrong epoch | refused, `DL001` | PASS |
| table constraint | accepts `budget_exhausted`, refuses `budget_bogus` (23514) | PASS |
| grants | `anon` and `authenticated` cannot execute the RPC; `service_role` can | PASS |

## Limits

- Video stage only. The region stage of the same RPC was not exercised here.
- The ten cases run as the owner for fixtures and as `service_role` for the RPC. The RPC itself is `security invoker`.
- Retry timing is checked only as "a retry is scheduled", not its delay.
- The migration runs on a partial v3 chain (see above), not on the full repository history or on Supabase.
- The original `20261001041627` parse error is evidence about the repository file. Whether development applied that file
  as written is not established here; this check did not read development.
