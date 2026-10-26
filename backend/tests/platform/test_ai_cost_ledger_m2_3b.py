"""M2.3b: static checks of the draft migration `20261021140000_ai_cost_ledger_m2_3b` (not applied). The behaviour is in
the PostgreSQL harness (`work_key_and_read_rule`, run on a local cluster); this file keeps the SQL honest offline."""
import re

from scripts.platform import verify_ledger_pg_m2_3a as harness

SQL = harness.MIGRATION_B.read_text(encoding="utf-8")
SQL_A = harness.MIGRATION.read_text(encoding="utf-8")
RESERVE_SIG = "v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid)"


def test_it_is_a_draft_that_follows_the_m2_3a_migration():
    assert "DRAFT" in SQL and "NOT APPLIED" in SQL
    assert "20261021130000_ai_cost_ledger_m2_3a" in SQL
    assert harness.MIGRATION_B.name > harness.MIGRATION.name  # applied after M2.3a


def test_the_old_reserve_signature_is_dropped_and_the_new_one_has_a_defaulted_work_key():
    assert "drop function if exists v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer);" in SQL
    assert "p_ttl_seconds integer, p_work_key uuid default null" in SQL
    assert SQL.count("create or replace function v3.reserve_ai_budget(") == 1


def test_the_work_key_is_stored_and_checked_on_replay_in_both_branches():
    assert SQL.count("c.work_key is distinct from p_work_key") == 2
    insert = SQL.split("insert into v3.ai_cost_calls (")[1].split(";")[0]
    assert "work_key" in insert and "p_work_key" in insert


def test_no_budget_scope_is_created_for_recording_and_the_cap_logic_is_unchanged():
    # Recorded calls carry no scope; the cap path is the M2.3a one, byte for byte apart from the new column.
    cap_block = SQL_A.split("if p_scope_id is not null then\n    if s.locked_at")[1].split("end if;\n  insert")[0]
    assert cap_block in SQL.replace("\r\n", "\n")


def test_the_reserve_grants_name_the_new_signature_and_only_the_service_role_gets_it():
    assert f"revoke all on function {RESERVE_SIG}\n  from public, anon, authenticated;" in SQL
    assert f"grant execute on function {RESERVE_SIG}\n  to service_role;" in SQL
    assert "grant execute on function v3.reserve_ai_budget(" not in SQL.replace(RESERVE_SIG, "")


def test_the_read_rule_is_a_view_with_security_invoker_that_changes_no_row():
    view = SQL.split("create or replace view v3.ai_cost_call_charges")[1].split(";")[0]
    assert "with (security_invoker = true)" in SQL
    assert "from v3.ai_cost_calls c" in view
    assert "'overdue_reserved'" in view and "'open'" in view
    assert re.search(r"when x\.charge_basis = 'overdue_reserved' then x\.reserved_usd", view)
    assert not re.search(r"\b(insert|update|delete)\b", view, re.IGNORECASE)  # a read rule, never a transition


def test_both_view_columns_read_one_as_of_time_and_charged_follows_the_basis():
    # Two clock_timestamp() calls could land on opposite sides of expires_at within one row; statement_timestamp()
    # is one value per statement, and charged_usd is derived from charge_basis, so the pair cannot disagree.
    view = SQL.split("create or replace view v3.ai_cost_call_charges")[1].split(";")[0]
    assert "clock_timestamp" not in view and view.count("statement_timestamp()") == 1
    assert "stored_charged_usd" in view and "x.charge_basis = 'overdue_reserved'" in view


def test_the_view_is_for_the_service_role_only_and_the_schema_reloads():
    assert "revoke all on v3.ai_cost_call_charges from public, anon, authenticated;" in SQL
    assert "grant select on v3.ai_cost_call_charges to service_role;" in SQL
    assert "notify pgrst, 'reload schema';" in SQL


def test_the_new_column_is_nullable_and_indexed_only_where_present():
    assert "add column if not exists work_key uuid;" in SQL
    assert "where work_key is not null" in SQL


def test_the_harness_reserve_takes_the_work_key_as_its_ninth_argument():
    assert harness.FUNCTIONS["reserve_ai_budget"][-1] == "uuid"
    assert len(harness.FUNCTIONS["reserve_ai_budget"]) == 9
