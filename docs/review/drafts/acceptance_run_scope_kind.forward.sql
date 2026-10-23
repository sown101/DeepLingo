-- DRAFT. NOT APPLIED. Not under supabase/migrations/ on purpose: it must be placed there, with a timestamp later than the
-- current head, only after the owner approves the acceptance run. Forward-only: no existing migration is edited.
--
-- Purpose: admit one new scope kind, 'acceptance_run', so one run's requests (text, speech-to-text, text-to-speech and
-- pronunciation assessment) hold a single scope with one cap. Nothing else changes: no table, column, RPC, grant or RLS.
--
-- Before applying, confirm the constraint name in the target database. PostgreSQL names an inline column check
-- <table>_<column>_check, so the expected name is ai_budget_scopes_kind_check; the migration stops if it differs.

begin;

do $$
begin
  if not exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'v3' and t.relname = 'ai_budget_scopes' and c.conname = 'ai_budget_scopes_kind_check'
      and c.contype = 'c'
  ) then
    raise exception 'expected constraint v3.ai_budget_scopes.ai_budget_scopes_kind_check not found; nothing changed';
  end if;
end
$$;

alter table v3.ai_budget_scopes drop constraint ai_budget_scopes_kind_check;

alter table v3.ai_budget_scopes add constraint ai_budget_scopes_kind_check
  check (kind in ('region_preparation', 'video_preparation', 'acceptance_run'));

commit;

-- Verification (run after applying, read only):
--   select pg_get_constraintdef(c.oid) from pg_constraint c
--     join pg_class t on t.oid = c.conrelid join pg_namespace n on n.oid = t.relnamespace
--    where n.nspname = 'v3' and t.relname = 'ai_budget_scopes' and c.conname = 'ai_budget_scopes_kind_check';
--   expected: CHECK ((kind = ANY (ARRAY['region_preparation'::text, 'video_preparation'::text, 'acceptance_run'::text])))
--
-- Rollback: forward-only. The change is reverted by a NEW migration that drops 'acceptance_run' from the check, and only
-- when no v3.ai_budget_scopes row has kind 'acceptance_run' (the migration must count them first and refuse otherwise).
