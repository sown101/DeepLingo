"""Static checks: the looked-up words table is dropped after nothing reads or writes it. Read-only."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase" / "migrations" / "20261119120000_drop_looked_up_concepts.sql"
PREVIOUS_PURGE = ROOT / "supabase" / "migrations" / "20261114100000_activity_log_study_requests.sql"


def _sql(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_the_purge_is_rewritten_without_the_table_before_it_is_dropped() -> None:
    sql = _sql(MIGRATION)
    drop = sql.index("drop table if exists v3.learner_looked_up_concepts")
    assert sql.index("create or replace function v3.purge_expired_learner_data(") < drop
    assert "learner_looked_up_concepts" not in sql[:drop]
    assert "drop function if exists v3.record_looked_up_concept(uuid, uuid, text);" in sql
    assert "cascade" not in sql


def test_the_other_purge_steps_are_unchanged() -> None:
    old, new = _sql(PREVIOUS_PURGE), _sql(MIGRATION)
    for step in ("delete from v3.learner_speech_transcripts where id in (\n    select id from v3.learner_speech_transcripts "
                 "where occurred_at <= now() - interval '12 months' limit p_limit);",
                 "delete from v3.learner_pronunciation_scores where id in (\n    select id from v3.learner_pronunciation_scores "
                 "where occurred_at <= now() - interval '12 months' limit p_limit);"):
        assert step in old and step in new


def test_no_backend_code_names_the_table_or_its_function() -> None:
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "learner_looked_up_concepts" not in text, path
        assert "record_looked_up_concept" not in text, path
