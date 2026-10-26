"""The three unapplied migrations are applied in file order: B4.2, then the drops (B1, B3). Static checks only."""
import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
B42 = "20261027110000_graded_attempt_b4_2.sql"
B1 = "20261027120000_drop_ai_cost_ledger_b1.sql"
B3 = "20261027130000_drop_mastery_review_session_b3.sql"


def _sql(name: str) -> str:
    lines = (MIGRATIONS / name).read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_file_order_is_the_apply_order() -> None:
    names = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    assert names.index(B42) < names.index(B1) < names.index(B3)
    assert not [name for name in names if name.startswith(("20261027090000", "20261027100000"))]


def test_every_drop_of_the_ledger_is_if_exists_and_children_go_first() -> None:
    sql = _sql(B1)
    drops = re.findall(r"^drop [^;]+;", sql, flags=re.M)
    assert drops and all(" if exists " in drop for drop in drops)
    assert "drop function if exists v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer, uuid);" in sql
    assert "drop function if exists v3.reserve_ai_budget(uuid, uuid, text, text, text, text, numeric, integer);" in sql
    assert sql.index("drop table if exists v3.ai_cost_calls") < sql.index("drop table if exists v3.ai_budget_scopes")
    assert sql.index("drop view") < sql.index("drop table")
    assert "charge_new_video_import" not in sql and "learner_new_video_imports" not in sql  # the import limit stays


def test_the_drops_say_they_come_after_b4_2() -> None:
    for name in (B1, B3):
        header = (MIGRATIONS / name).read_text(encoding="utf-8").split("\n\n", 1)[0]
        assert "20261027110000_graded_attempt_b4_2" in header and "file order = apply" in header
