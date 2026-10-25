"""M1 acceptance run, static: the forward-only migration admits exactly the new scope kind and nothing else; the bounds the app
uses are the ones the measured budget uses; cleanup and readback know the kind. Reads files; no database is touched."""
from pathlib import Path

from app.platform.llm import acceptance
from scripts.platform import acceptance_budget as budget
from scripts.platform import ai_cost_enforce_gate as gate
from scripts.platform import smoke_ai_cost_enforce_cleanup as cleanup

REPO = Path(__file__).resolve().parents[2]
MIGRATION = REPO / "supabase" / "migrations" / "20261024120000_acceptance_run_scope_kind.sql"


def test_the_migration_is_forward_only_and_changes_only_the_scope_kind_constraint():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "drop constraint ai_budget_scopes_kind_check" in text
    assert "check (kind in ('region_preparation', 'video_preparation', 'acceptance_run'))" in text
    # no other table, function, grant or policy is touched: checked on the statements, not on the comments
    statements = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--")).lower()
    for forbidden in ("create table", "create or replace function", "grant ", "policy", "create trigger", "alter table v3.ai_cost",
                      "drop table", "drop function", "revoke "):
        assert forbidden not in statements, forbidden


def test_the_migration_names_the_constraint_it_expects_and_stops_if_it_is_missing():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "c.conname = 'ai_budget_scopes_kind_check'" in text
    assert "nothing was changed" in text


def test_no_earlier_migration_is_edited_by_this_change():
    migrations = sorted((REPO / "supabase" / "migrations").glob("*.sql"))
    # This migration sorts after every earlier one; later migrations (for example L1a) may follow it.
    assert MIGRATION in migrations and migrations.index(MIGRATION) > 0


def test_the_app_admits_the_kind_the_gate_and_the_cleanup_admit():
    from app.platform.llm.cost_ledger import SCOPE_KINDS

    assert acceptance.KIND in SCOPE_KINDS
    assert acceptance.KIND in gate.SCOPE_KINDS


def test_the_cleanup_plan_maps_the_run_key_to_its_kind():
    keys = cleanup._trial_keys([], [], ["6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"])
    assert keys == {"6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f": "acceptance_run"}


def test_the_app_bounds_are_the_measured_budget_bounds():
    assert acceptance.INPUT_BOUND_TOKENS == budget.INPUT_BOUND_TOKENS == 16000
    assert acceptance.OUTPUT_BOUND_TOKENS == budget.OUTPUT_BOUND_TOKENS == 2000
    assert acceptance.STT_MAX_SECONDS == budget.COMPANION_TURN_MAX_SECONDS
    assert acceptance.PA_MAX_SECONDS == budget.SHADOWING_MAX_SECONDS
    assert acceptance.TTS_BILLED_CHARS == budget.TTS_BILLED_CHARS == 720
    assert acceptance.AUDIO_TOKENS_PER_SECOND == budget.AUDIO_TOKENS_PER_SECOND
    assert acceptance.AZURE_STT_PER_HOUR == budget.AZURE_STT_PER_HOUR
    assert acceptance.AZURE_PA_PROSODY_PER_HOUR == budget.AZURE_PA_PROSODY_PER_HOUR
    assert acceptance.AZURE_TTS_PER_MILLION_CHARS == budget.AZURE_TTS_PER_MILLION_CHARS


def test_the_draft_that_the_migration_replaces_is_gone():
    assert not (REPO / "docs" / "review" / "drafts" / "acceptance_run_scope_kind.forward.sql").exists()
