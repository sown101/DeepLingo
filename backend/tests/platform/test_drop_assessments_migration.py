"""B4.3 static checks: the Assessment chain is dropped after B4.2 and nothing active still reads it. Read-only."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "supabase" / "migrations"
B43 = "20261027140000_drop_assessments_b4_3.sql"
APP = ROOT / "app"


def _sql() -> str:
    lines = (MIGRATIONS / B43).read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def _function(sql: str, name: str) -> str:
    start = sql.index(f"create or replace function {name}(")
    return sql[start:sql.index("$$;", sql.index("$$", sql.index("as $$", start) + 5)) + 3]


def test_b43_is_the_last_file_of_the_cleanup_chain() -> None:
    names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    assert names.index("20261027110000_graded_attempt_b4_2.sql") < names.index(
        "20261027120000_drop_ai_cost_ledger_b1.sql") < names.index(
        "20261027130000_drop_mastery_review_session_b3.sql") < names.index(B43)
    # Later migrations may follow it; the four cleanup files stay consecutive.
    assert names[names.index(B43) - 1] == "20261027130000_drop_mastery_review_session_b3.sql"


def test_it_is_forward_only_and_never_cascades() -> None:
    sql = _sql()
    assert "cascade" not in sql
    assert not re.search(r"\bdelete from\b", sql)
    assert not re.search(r"\btruncate\b", sql)


def test_it_counts_what_it_removes_before_removing_it() -> None:
    sql = _sql()
    count = sql.index("raise notice 'b4_3 before drop")
    assert count < sql.index("drop table if exists v3.assessment_applications")
    assert "from v3.assessments" in sql[:count]


def test_the_readers_no_longer_have_a_legacy_branch() -> None:
    sql = _sql()
    for name in ("v3.mark_concept_known", "v3.quick_review_next_snapshot"):
        body = _function(sql, name)
        assert "graded_at is not null" in body
        assert "assessment" not in body
    known = _function(sql, "v3.mark_concept_known")
    assert "max(t.id::text)::uuid" in known and "attempt_id" in known
    assert "learner_known_concepts" in known and "assessment_id" not in known


def test_the_drops_come_in_dependency_order() -> None:
    sql = _sql()
    replaced = sql.index("create or replace function v3.quick_review_next_snapshot(")
    assert sql.index("drop function if exists v3.apply_first_video_learning_assessment(jsonb)") > replaced
    functions = sql.index("drop function if exists v3.apply_assessment_application(jsonb)")
    known_column = sql.index("alter table v3.learner_known_concepts drop column if exists assessment_id")
    event_column = sql.index("alter table v3.review_events drop column if exists assessment_id")
    applications = sql.index("drop table if exists v3.assessment_applications")
    assessments = sql.index("drop table if exists v3.assessments")
    enum = sql.index("drop type if exists v3.assessment_assessor_type")
    assert functions < known_column < assessments
    assert functions < event_column < assessments
    assert applications < assessments < enum


def test_every_drop_is_if_exists() -> None:
    drops = re.findall(r"^(?:drop|alter table [^;]* drop column) [^;]+;", _sql(), flags=re.M)
    assert drops and all("if exists" in drop for drop in drops), drops


def test_no_active_python_code_reads_the_assessment_tables() -> None:
    for path in APP.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert '"assessment_applications"' not in source, path
        assert 'table("assessments")' not in source and '"assessments",' not in source, path
        assert "apply_assessment_application" not in source, path
        assert "apply_first_video_learning_assessment" not in source, path


def test_the_shadowing_route_keeps_its_name_and_is_not_the_table() -> None:
    """`/shadowing/assessments` is the speaking route, unrelated to the dropped table."""
    routes = (APP / "modules" / "learning" / "api" / "speaking.py").read_text(encoding="utf-8")
    assert "/shadowing/assessments" in routes
