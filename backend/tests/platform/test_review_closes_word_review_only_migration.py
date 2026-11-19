"""Static checks: a correct review answer closes only word_review study requests. Read-only."""
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
MIGRATION = MIGRATIONS / "20261119100000_review_closes_word_review_only.sql"
PREVIOUS = MIGRATIONS / "20261116100000_drop_known_concepts.sql"
OLD_CLOSE = "and item_id = p_concept_id::text and status = 'open';"
NEW_CLOSE = "and item_id = p_concept_id::text and kind = 'word_review' and status = 'open';"


def _sql(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def _function(sql: str) -> str:
    start = sql.index("create or replace function v3.submit_review_answer(")
    return sql[start:sql.index("$function$;", sql.index("as $function$", start)) + 11]


def test_the_close_statement_filters_on_word_review() -> None:
    new = _function(_sql(MIGRATION))
    close = new[new.index("update v3.learner_study_requests"):new.index("get diagnostics closed")]
    assert "kind = 'word_review'" in close
    assert "kind = 'word_review'" not in _function(_sql(PREVIOUS))


def test_the_rest_of_the_function_is_unchanged() -> None:
    assert _function(_sql(MIGRATION)) == _function(_sql(PREVIOUS)).replace(OLD_CLOSE, NEW_CLOSE)


def test_it_keeps_the_grants() -> None:
    sql = _sql(MIGRATION)
    assert ("revoke all on function v3.submit_review_answer(uuid, uuid, jsonb, jsonb) "
            "from public, anon, authenticated;") in sql
    assert "grant execute on function v3.submit_review_answer(uuid, uuid, jsonb, jsonb) to service_role;" in sql
