import inspect
import ast
import pytest
from scripts.content.qualification import certify_phase2_v6b2f as proof


def test_explicit_authorization_and_canonical_module_commands():
    source=inspect.getsource(proof.main)
    assert 'required=True' in source
    assert "MODULE='scripts.content.qualification.certify_phase2_v6b2f'" in inspect.getsource(proof)
    assert "'-m',__name__" not in inspect.getsource(proof)


def test_no_schema_repair_shared_purge_or_wrong_topology():
    source=inspect.getsource(proof)
    assert 'apply_migration' not in source and '.purge(' not in source and 'pkill' not in source
    assert 'hosted.actor(mode' in source
    assert "'prefork' in actual['pool']['implementation'].lower()" in source
    assert 'CONTENT_WORK_LEASE_SECONDS' in source


def test_real_faults_and_durable_recovery_not_db_timestamp_edits():
    source=inspect.getsource(proof)
    assert 'os._exit(86)' in source
    assert "os.kill(window['pid'],signal.SIGKILL)" in source
    assert 'redis://127.0.0.1:1/0' in source
    tree=ast.parse(source)
    assert not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='update'
        and isinstance(n.func.value,ast.Call) and isinstance(n.func.value.func,ast.Attribute)
        and n.func.value.func.attr=='table' for n in ast.walk(tree))
    assert "row=intent('death')" in source  # fault window also requires authoritative DB state


def test_fencing_checks_business_hashes_both_stages():
    source=inspect.getsource(proof.proof)
    assert "('death','transcript',2),('prep_transient','learning_preparation',1)" in source
    assert 'business(case)==prior' in source
    assert "except StaleContentClaim:pass" in source


def test_failure_does_not_claim_certification_pass():
    source=inspect.getsource(proof.proof)
    assert "evidence['verdict']='BLOCKED'" in source
    assert 'FINAL AUDIT/REGRESSION PENDING' in source
    assert "run.checkpoint('cleanup','CLEANED'" in source


def test_audit_accepts_only_scoped_core_and_completed_supplement():
    from scripts.content.qualification import audit_phase2_v6b2f as audit
    source=inspect.getsource(audit.retained)
    assert "CORE HTTP/PROCESS GATES PASS; supplementary security/Practice/Review gates still required" in source
    assert "cas_security['verdict']=='PASS'" in source
    assert "all(cas['gates'][k]['pass']" in source


def test_audit_uses_actual_worker_receipt_contract():
    from scripts.content.qualification import audit_phase2_v6b2f as audit
    source=inspect.getsource(audit.main)
    assert "e['result'].get('work_intent_id')==death['id']" in source
    assert "e['result'].get('status')=='not_claimed'" in source


def test_stopped_run_cleanup_audit_cannot_certify_matrix_or_mutate_hosted_state():
    from scripts.content.qualification import audit_phase2_cleanup_v6b2f as audit
    source=inspect.getsource(audit)
    assert "evidence['verdict']=='BLOCKED'" in source
    assert 'BLOCKED — MATRIX INCOMPLETE' in source
    assert '.delete(' not in source and '.update(' not in source and '.purge(' not in source
    assert 'fingerprints==evidence' in source and 'same_process' in source
