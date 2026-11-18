"""Static checks: learner tables lose their client write grants and cascading foreign keys get indexes. Read-only."""
import re
from pathlib import Path

MIGRATION = (Path(__file__).resolve().parents[2] / "supabase" / "migrations"
             / "20261118090000_backend_only_writes_and_fk_indexes.sql")
TABLES = ("profiles", "saved_concepts", "word_groups", "word_group_items")


def _sql() -> str:
    lines = MIGRATION.read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_the_client_role_can_no_longer_write_the_learner_tables() -> None:
    sql = _sql()
    assert ("revoke insert, update, delete on " + ", ".join(f"v3.{table}" for table in TABLES)
            + " from authenticated;") in sql
    assert not re.search(r"grant\s+[^;]*\s+to\s+(authenticated|anon)", sql)
    for policy in re.findall(r"create policy[^;]+;", sql):
        assert "for select to authenticated" in policy, policy  # read-only policies only


def test_every_new_index_is_on_a_v3_table_and_nothing_is_dropped_but_policies() -> None:
    sql = _sql()
    assert len(re.findall(r"create index if not exists \w+\s+on v3\.\w+ \(", sql)) == 13
    assert re.findall(r"\bdrop (\w+)", sql) == ["policy"] * 7
    assert "cascade" not in sql
