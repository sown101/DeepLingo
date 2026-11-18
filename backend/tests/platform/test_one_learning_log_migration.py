"""Static checks: the two duplicate activity tables are copied into the learning log, then dropped. Read-only."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase" / "migrations" / "20261118100000_one_learning_log.sql"
GONE = ("learner_practice_events", "learner_speaking_activity")


def _sql() -> str:
    lines = MIGRATION.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_rows_are_copied_once_before_the_tables_are_dropped() -> None:
    sql = _sql()
    first_drop = sql.index("drop table")
    assert sql.count("insert into v3.learner_activity_log") == 2
    assert sql.index("insert into v3.learner_activity_log") < first_drop
    assert sql.count("on conflict (user_id, client_event_id) do nothing") == 2  # a row written twice stays once
    for prefix in ("'dictation:'", "'lookup:'", "'region_question:'"):
        assert prefix in sql  # the client_event_id the backend writes
    assert [line.strip() for line in sql.splitlines() if line.startswith("drop")] == [
        f"drop table v3.{table};" for table in GONE]
    assert "cascade" not in sql


def test_nothing_in_the_backend_still_names_the_dropped_tables() -> None:
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not any(table in text for table in GONE), path


def test_the_conversation_cutoff_is_read_before_any_row_is_copied() -> None:
    # Copying the practice rows first moved "the oldest row of the log" back and dropped older conversations.
    sql = _sql()
    conversations = sql.index("insert into v3.learner_activity_log (user_id, language_code, client_event_id, kind, outcome")
    practice = sql.index("insert into v3.learner_activity_log (user_id, language_code, client_event_id, kind, item_type")
    assert conversations < practice < sql.index("drop table")
