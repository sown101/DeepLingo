from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
DROP = MIGRATIONS / "20261027100000_drop_mastery_review_session_b3.sql"


def _sql() -> str:
    lines = DROP.read_text(encoding="utf-8").casefold().splitlines()
    return " ".join(line for line in lines if not line.lstrip().startswith("--"))


def test_the_replaced_application_rpc_no_longer_touches_mastery_or_skill_states() -> None:
    sql = _sql()
    body = sql[sql.index("create or replace function v3.apply_assessment_application"):sql.index("drop function")]
    assert "concept_mastery" not in body and "learner_skill_states" not in body
    assert "v3.review_states" in body and "v3.review_events" in body and "v3.assessment_applications" in body
    assert "grant execute on function v3.apply_assessment_application(jsonb) to service_role" in body


def test_the_drops_run_after_the_function_replacement_and_never_cascade() -> None:
    sql = _sql()
    assert "cascade" not in sql
    replaced = sql.index("create or replace function v3.apply_assessment_application")
    for statement in (
        "drop function if exists v3.start_or_resume_review_session(",
        "drop function if exists v3.review_materialization_result(v3.review_materializations, boolean)",
        "drop table if exists v3.review_materializations",
        "drop table if exists v3.learner_skill_states",
        "drop table if exists v3.concept_mastery",
    ):
        assert sql.index(statement) > replaced
    assert sql.index("drop function if exists v3.review_materialization_result") < sql.index(
        "drop table if exists v3.review_materializations")


def test_the_scheduling_tables_the_forecast_reads_are_kept() -> None:
    sql = _sql()
    assert "drop table if exists v3.review_states" not in sql
    assert "drop table if exists v3.review_events" not in sql
    assert "drop table if exists v3.assessment_applications" not in sql
