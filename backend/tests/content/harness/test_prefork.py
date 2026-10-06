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
        harness.configure({'round': '6B-2F-C2', 'broker': 'redis://shared.example:6379',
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
