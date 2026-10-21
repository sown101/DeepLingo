from pathlib import Path
import subprocess
import sys

import pytest

from scripts.content.qualification import qualify_prefork_v6b2fc2 as harness


def test_no_credential_or_http_client_creation_on_worker_import():
    code = """
import supabase, openai
def forbidden(*args, **kwargs):
    raise AssertionError('network client created at import')
supabase.create_client = forbidden
openai.OpenAI = forbidden
import app.modules.content.worker.tasks
from app.platform.supabase import supabase_client, supabase_service_client
assert supabase_client._cache._client is None
assert supabase_service_client._cache._client is None
print('lazy-import-pass')
"""
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'lazy-import-pass' in result.stdout


def test_local_harness_rejects_hosted_environment(monkeypatch):
    monkeypatch.setattr(harness.sys, 'platform', 'linux')
    with pytest.raises(AssertionError):
        harness.configure({'round': harness.ROUND, 'broker': 'redis://shared.example:6379',
                           'supabase_url': 'https://sqlcckgdfxyrepqawahn.supabase.co'})


def test_local_harness_rejects_wrong_round(monkeypatch):
    monkeypatch.setattr(harness.sys, 'platform', 'linux')
    with pytest.raises(AssertionError):
        harness.configure({'round': '6B-2F', 'broker': 'redis://127.0.0.1:6379',
                           'supabase_url': 'http://127.0.0.1:9999'})


def test_limits_and_recovery_are_proof_only():
    source = Path(harness.__file__).read_text()
    assert source.count('task.soft_time_limit, task.time_limit = 5, 10') == 2
    assert "CONTENT_WORK_LEASE_SECONDS='15'" in source
    assert 'next_retry_at' not in source  # Never rewrite durable retry dates.
    assert 'flushdb' not in source and 'purge(' not in source


# --- M2 phase C: current worker SQL and the region stage -------------------------------------------

from scripts.content.qualification import current_worker_schema as schema  # noqa: E402


def test_the_harness_runs_the_current_worker_sql_and_the_region_stage():
    source = Path(harness.__file__).read_text()
    assert 'current_worker_schema.apply(pg)' in source and "'current_worker_sql': current_sql" in source
    assert 'worker.build_region_preparation_service = lambda client, claim: RegionPreparation(client, claim)' in source
    assert source.count('worker.prepare_video_region):') == 2  # worker and producer limits
    assert "'complete_claimed_region_preparation'" in source
    for case in ('region_healthy', 'hang_region', 'poison_region', 'region_after'):
        assert f"'{case}'" in source
    assert "AI_PROVIDER='fake'" in source and "GEMINI_API_KEY=''" in source


def test_each_worker_function_comes_from_its_newest_migration():
    # Pinned on 2026-10-21; the same bodies were verified equal (md5 of prosrc) on the dev database.
    # A new migration redefining one of them changes this map: re-run the qualification then.
    assert {name: schema.latest_definition(name)[0] for name in schema.WORKER_FUNCTIONS} == {
        'lock_current_content_claim': '20260930040000_content_worker_lease_fencing_v6b2c.sql',
        'lock_current_preparation_claim': '20261019120000_region_preparation_m1s2.sql',
        'claim_leased_content_work': '20261019120000_region_preparation_m1s2.sql',
        'complete_claimed_transcript': '20260930040000_content_worker_lease_fencing_v6b2c.sql',
        'complete_claimed_preparation': '20260930040000_content_worker_lease_fencing_v6b2c.sql',
        'complete_claimed_region_preparation': '20261019120000_region_preparation_m1s2.sql',
        # M2.3c DRAFT redefines this function (budget failure codes); re-qualify on dev before it is applied.
        'record_content_work_failure': '20261021150000_ai_budget_failure_codes_m2_3c.sql',
        'recover_expired_content_work': '20261019120000_region_preparation_m1s2.sql',
    }


def test_the_newest_definition_wins_within_and_across_files(tmp_path):
    (tmp_path / '20260101000000_a.sql').write_text(
        "create function v3.f(a int) returns int language sql as $$ select 1 $$;\n")
    (tmp_path / '20260201000000_b.sql').write_text(
        "create or replace function v3.f(a int) returns int language sql as $$ select 2 $$;\n"
        "create or replace function v3.f(a int) returns int language sql as $$ select 3 $$;\n"
        "create or replace function v3.f_other() returns int language sql as $$ select 9 $$;\n")
    source, sql = schema.latest_definition('f', tmp_path)
    assert source == '20260201000000_b.sql' and 'select 3' in sql and 'f_other' not in sql
    with pytest.raises(LookupError):
        schema.latest_definition('missing', tmp_path)


def test_the_assembled_sql_drops_old_overloads_and_grants_only_the_service_role():
    sql, sources = schema.assemble()
    assert 'create table if not exists v3.video_region_preparations' in sql
    assert 'add column if not exists region_preparation_id' in sql and 'video_work_intents_one_active_region_idx' in sql
    for name in schema.WORKER_FUNCTIONS:
        assert sql.index(f"p.proname = '{name}'") < sql.index(f'function v3.{name}(', sql.index(f"p.proname = '{name}'"))
    assert "grant execute on function ' || f || ' to service_role" in sql and 'anon' not in sql.split('$grant$')[1]
