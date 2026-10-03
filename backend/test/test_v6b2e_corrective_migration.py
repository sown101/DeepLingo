"""Offline corrective artifact contracts; real compile evidence uses opt-in runner."""
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'supabase/migrations/20261001041627_content_retry_policy_v6b2e.sql'
NEW = ROOT / 'supabase/migrations/20261001115831_content_retry_policy_v6b2e_corrective.sql'


def test_failed_reviewed_artifact_preserved_byte_for_byte():
    assert hashlib.sha256(OLD.read_bytes()).hexdigest() == '81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e'


def test_function_bodies_change_only_three_expression_boundaries():
    pattern = r'create (?:or replace )?function v3\.(\w+)\([\s\S]*?\$\$;'
    old = re.findall(pattern, OLD.read_text())
    new = re.findall(pattern, NEW.read_text())
    assert old == new and len(new) == 5
    old_bodies = re.finditer(pattern, OLD.read_text())
    new_bodies = re.finditer(pattern, NEW.read_text())
    needle = "case when i.stage = 'transcript' then 4 else 3 end"
    for before, after in zip(old_bodies, new_bodies):
        assert before.group().replace(needle, '(' + needle + ')') == after.group()
    assert NEW.read_text().count('(' + needle + ')') == 3


def test_corrective_is_self_contained_with_strict_preconditions():
    sql = NEW.read_text()
    assert 'do $$ begin' in sql and "errcode = '55000'" in sql
    assert 'requires reviewed 6B-2B/2C/2D structures' in sql
    assert 'requires fully rolled-back original 6B-2E state' in sql
    assert 'add column failure_class text' in sql and 'create function v3.record_content_work_failure(' in sql
    assert 'add column if not exists' not in sql.lower()
    assert sql[sql.index('alter table v3.video_work_intents'):].replace(
        "(case when i.stage = 'transcript' then 4 else 3 end)",
        "case when i.stage = 'transcript' then 4 else 3 end") == OLD.read_text()[OLD.read_text().index('alter table v3.video_work_intents'):]


def test_offline_suite_inspects_corrective_not_failed_artifact():
    source = (ROOT / 'test/test_v6b2e_content_retry_policy.py').read_text()
    assert "MIGRATION = ROOT / 'supabase/migrations/" + NEW.name + "'" in source
