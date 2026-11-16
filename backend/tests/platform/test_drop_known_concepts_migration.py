"""Static checks: the known-words table is dropped after nothing reads it. Read-only."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase" / "migrations" / "20261116100000_drop_known_concepts.sql"
FUNCTIONS = ("review_answer_context", "review_deck_cards", "review_deck_counts", "submit_review_answer",
             "speaking_review_context", "commit_speaking_review", "complete_speaking_session")


def _sql() -> str:
    lines = MIGRATION.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_the_functions_are_rewritten_before_the_table_is_dropped() -> None:
    sql = _sql()
    drop = sql.index("drop table if exists v3.learner_known_concepts")
    for name in FUNCTIONS:
        assert sql.index(f"create or replace function v3.{name}(") < drop, name
    assert "learner_known_concepts" not in sql[:drop]


def test_it_never_cascades() -> None:
    assert "cascade" not in _sql()


def test_no_backend_code_or_other_active_sql_reads_the_table() -> None:
    names = sorted(path.name for path in (ROOT / "supabase" / "migrations").glob("*.sql"))
    assert names[-1] >= MIGRATION.name
    for path in (ROOT / "app").rglob("*.py"):
        assert "learner_known_concepts" not in path.read_text(encoding="utf-8"), path
