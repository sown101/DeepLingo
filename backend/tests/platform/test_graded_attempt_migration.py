"""Static checks of the B4.2 migration (its SQL has not been executed anywhere; these only read the file)."""
import re
from pathlib import Path

MIGRATION = (Path(__file__).resolve().parents[2] / "supabase" / "migrations"
             / "20261027110000_graded_attempt_b4_2.sql")


def _sql() -> str:
    lines = MIGRATION.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def _function(sql: str, name: str) -> str:
    start = sql.index(f"create or replace function {name}(")
    return sql[start:sql.index("$$;", sql.index("$$", sql.index("as $$", start) + 5)) + 3]


def test_the_migration_is_additive() -> None:
    sql = _sql()
    assert not re.search(r"\bdrop (table|function|type|view|column)\b", sql)
    assert "cascade" not in sql
    assert "delete from" not in sql


def test_the_new_rpc_is_service_only() -> None:
    sql = _sql()
    assert "revoke all on function v3.submit_graded_attempt(jsonb) from public, anon, authenticated;" in sql
    assert "grant execute on function v3.submit_graded_attempt(jsonb) to service_role;" in sql
    assert "security invoker" in _function(sql, "v3.submit_graded_attempt")


def test_the_backfill_runs_with_the_immutability_trigger_off_and_back_on() -> None:
    sql = _sql()
    off = sql.index("alter table v3.attempts disable trigger attempts_immutable;")
    update = sql.index("update v3.attempts as t")
    on = sql.index("alter table v3.attempts enable trigger attempts_immutable;")
    assert off < update < on


def test_the_backfill_takes_unapplied_assessments_and_one_attempt_per_activity() -> None:
    """An answer whose application never completed is still a graded answer; the unique index needs one per activity."""
    sql = _sql()
    chosen = sql[sql.index("with chosen as ("):sql.index("update v3.attempts as t")]
    assert "distinct on (t.activity_id, t.user_id)" in chosen
    assert "left join v3.assessment_applications" in chosen  # applied first, but not required
    assert "where a.overall_score in (0, 1)" in chosen
    assert "(aa.id is not null) desc" in chosen and "t.attempt_number" in chosen
    update = sql[sql.index("update v3.attempts as t"):sql.index("alter table v3.attempts enable trigger attempts_immutable;")]
    assert "from chosen as c" in update and "where t.id = c.attempt_id" in update
    assert sql.index("with chosen as (") < sql.index("create unique index if not exists attempts_one_graded_per_activity_idx")


def test_the_first_graded_answer_closes_the_activity() -> None:
    sql = _sql()
    assert ("create unique index if not exists attempts_one_graded_per_activity_idx\n"
            "  on v3.attempts (activity_id, user_id) where graded_at is not null;") in sql
    body = _function(sql, "v3.submit_graded_attempt")
    reused = body.index("'reused'")
    answered = body.index("activity_answered")
    closed = body.index("activity_closed")
    insert = body.index("insert into v3.attempts")
    assert reused < answered < closed < insert
    assert "for update of a" in body.split("insert into v3.attempts")[0]


def test_the_rpc_writes_the_review_change_and_ladder_event_in_the_same_transaction() -> None:
    body = _function(_sql(), "v3.submit_graded_attempt")
    assert body.index("insert into v3.attempts") < body.index("update v3.review_states")
    assert body.index("update v3.review_states") < body.index("insert into v3.review_events")
    assert body.index("insert into v3.review_events") < body.index("insert into v3.target_events")
    assert "on conflict (user_id, event_key) do nothing" in body
    assert "assessment" not in body.replace("graded_attempt_conflict", "")
    assert "p_payload->>'attempt_id'" in body  # the caller names the Attempt its event and key refer to


def test_the_rpc_rejects_a_null_or_inconsistent_payload() -> None:
    body = _function(_sql(), "v3.submit_graded_attempt")
    assert "if not coalesce(" in body and "message = 'invalid_submission'" in body
    assert "(v_effects = 'review_state') = (v_review is not null)" in body


def test_the_readers_prefer_graded_attempts_and_accept_a_legacy_applied_assessment_only_for_ungraded_ones() -> None:
    """Between applying the file and deploying the application, the old version still stores answers the old way."""
    sql = _sql()
    for name in ("v3.mark_concept_known", "v3.quick_review_next_snapshot"):
        body = _function(sql, name)
        assert "graded_at is not null" in body
        assert "v3.assessment_applications" in body  # the legacy branch, removed by B4.3
    known = _function(sql, "v3.mark_concept_known")
    assert "left join v3.assessments a on a.attempt_id = t.id and t.graded_at is null" in known
    assert "order by sa.id, coalesce(t.graded_at, aa.applied_at) desc" in known
    snapshot = _function(sql, "v3.quick_review_next_snapshot")
    assert snapshot.count("ap.attempt_id = t.id and ap.user_id = p_user_id") == 2  # the open question and the applied ids


def test_the_rpc_never_reads_or_writes_assessments() -> None:
    body = _function(_sql(), "v3.submit_graded_attempt")
    assert "v3.assessments" not in body and "v3.assessment_applications" not in body


def test_a_key_stored_meanwhile_for_another_activity_is_a_submission_conflict_not_a_raw_error() -> None:
    body = _function(_sql(), "v3.submit_graded_attempt")
    insert = body.index("insert into v3.attempts")
    conflict = body.index("on conflict (user_id, submission_id) do nothing returning * into v_attempt;")
    refused = body.index("raise exception using errcode = '23505', message = 'submission_conflict';", conflict)
    assert insert < conflict < refused < body.index("if v_review is not null then")
    assert "if not found then" in body[conflict:refused]


def test_review_events_no_longer_need_an_assessment() -> None:
    sql = _sql()
    assert "alter table v3.review_events alter column assessment_id drop not null;" in sql
    assert "drop constraint if exists review_events_assessment_fk" in sql
    assert "create unique index if not exists review_events_attempt_unique" in sql
