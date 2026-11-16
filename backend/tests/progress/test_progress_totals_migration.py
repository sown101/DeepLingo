"""Static checks on the progress totals function: one learner, read-only, service role only. Read-only."""
from pathlib import Path

MIGRATION = Path(__file__).resolve().parents[2] / "supabase" / "migrations" / "20261116110000_progress_totals.sql"
SIGNATURE = "v3.learner_progress_totals(uuid, text, timestamptz, integer)"


def _sql() -> str:
    lines = MIGRATION.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_only_the_service_role_may_call_it_and_it_runs_as_the_caller() -> None:
    sql = _sql()
    assert "stable security invoker set search_path = ''" in sql
    assert f"revoke all on function {SIGNATURE} from public, anon, authenticated;" in sql
    assert f"grant execute on function {SIGNATURE} to service_role;" in sql


def test_every_table_it_reads_is_narrowed_to_the_learner_and_nothing_is_written() -> None:
    sql = _sql()
    for alias, table in (("l", "learner_activity_log"), ("r", "review_states"), ("s", "learner_pronunciation_scores")):
        assert f"v3.{table} {alias}" in sql and f"{alias}.user_id = p_user_id" in sql, table
    for word in ("insert ", "update ", "delete ", "truncate ", "cascade"):
        assert word not in sql, word
