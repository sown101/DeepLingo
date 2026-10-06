import inspect
import re
from scripts.content.qualification import qualify_hosted_prefork_v6b2f as hosted
from scripts.content.qualification import launch_remaining_b205_wsl as outer


def test_retained_gates_are_skipped_in_remaining_mode():
    source=inspect.getsource(hosted.proof)
    assert "if not remaining_only:" in source
    assert "['poison_transcript','poison_prep','healthy_final'] if remaining_only" in source
    assert 'prior-evidence-validity-v6b2fc3.json' in source


def test_completed_cycles_and_durable_claim_budget_checks():
    source=inspect.getsource(hosted.proof)
    assert 'for cycle in [1,2]' in source
    assert "e['kind']=='task_finished'" in source
    assert "len({e['token_fingerprint'] for e in claims})==budget" in source
    assert 'range(1,budget+1)' in source


def test_outer_only_launches_remaining():
    source=inspect.getsource(outer)
    assert "'--remaining-only'" in source
    assert 'required=True' in source
    assert 'certification_plan' not in source


def test_drift_checked_before_fixture_mutation():
    source=inspect.getsource(hosted.proof)
    assert source.index('Production drift after preflight')<source.index('create_user')
    assert 'apply_migration' not in source


def test_actual_celery_child_exit_log_format():
    from scripts.content.qualification import audit_hosted_prefork_v6b2f as audit
    source=inspect.getsource(audit.main)
    pattern=re.search(r"matched=re.search\(r'([^']+)'",source).group(1)
    for text in ["Process 'ForkPoolWorker-2' pid:390 exited with 'signal 9 (SIGKILL)'",
                 "Process 'ForkPoolWorker-2' pid:390) exited with 'signal 9 (SIGKILL)'"]:
        assert re.search(pattern,text).group(1)=='390'


def test_durable_audit_uses_owned_identity_not_numeric_pid():
    from scripts.content.qualification import audit_hosted_prefork_v6b2f as audit
    source=inspect.getsource(audit.main)
    assert "same_process(e['identity'])" in source
    assert "if directory.parent==PRIVATE:" in source
