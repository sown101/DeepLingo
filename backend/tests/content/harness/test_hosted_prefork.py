"""Offline safety checks for the narrowly authorized hosted qualification."""
import inspect
import pytest
from scripts.content.qualification import qualify_hosted_prefork_v6b2f as proof


def test_explicit_development_authorization_required():
    with pytest.raises(RuntimeError, match='authorization'):
        proof.guard(False)


def test_windows_rejected(monkeypatch):
    monkeypatch.setattr(proof, 'development_guard', lambda authorized: None)
    monkeypatch.setattr(proof.sys, 'platform', 'win32')
    with pytest.raises(AssertionError, match='Linux'):
        proof.guard(True)


def test_wrong_manifest_rejected(monkeypatch):
    monkeypatch.setattr(proof, 'development_guard', lambda authorized: None)
    monkeypatch.setattr(proof.sys, 'platform', 'linux')
    with pytest.raises(AssertionError):
        proof.guard(True, {'round': proof.ROUND, 'project_ref': 'production'})


def test_real_pid_client_canonical_launcher_and_no_schema_repair():
    source = inspect.getsource(proof)
    assert 'worker.supabase_service = database.supabase_service' in source
    assert 'from scripts.content.run_content_worker import main' in source
    assert 'signal.SIGUSR1, signal.SIG_IGN' in source
    assert 'starvation_reserved' in source
    assert 'repo.record_failure(old' in source
    assert '.purge(' not in source
    assert 'next_retry_at\'] =' not in source
    assert 'apply_migration' not in source


def test_limits_scoped_to_proof_tasks(monkeypatch):
    from app.modules.content.worker import tasks as worker
    tasks = [worker.process_prepared_video_v3, worker.prepare_video_learning_content]
    for task in tasks:
        monkeypatch.setattr(task, 'soft_time_limit', task.soft_time_limit)
        monkeypatch.setattr(task, 'time_limit', task.time_limit)
    proof.limits()
    assert all((t.soft_time_limit, t.time_limit) == (5, 10) for t in tasks)
