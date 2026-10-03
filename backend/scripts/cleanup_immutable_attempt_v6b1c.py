"""Resume exact fixture cleanup from the redacted audit and private credentials."""
import json
from pathlib import Path
import sys
from smoke_android_product_loop import _guard, _headers, _table, _rows
from smoke_learning_session_ui_v6a8 import _auth_token
from smoke_immutable_attempt_v6b1c import Proof, REPORT, settings
import httpx

def main():
    _guard()
    assert settings.SUPABASE_URL.rstrip('/') == 'https://sqlcckgdfxyrepqawahn.supabase.co'
    directory = Path(sys.argv[1]).resolve()
    assert directory.name.startswith('deeplingo-v6b1c-')
    report = json.loads(REPORT.read_text())
    assert report['project_ref'] == 'sqlcckgdfxyrepqawahn'
    proof = Proof.__new__(Proof)  # No setup, new learners, or API processes.
    proof.directory = directory
    proof.report = report
    proof.users = []
    already_clean = []
    for audit in report['persistence_audit_before_cleanup']:
        state_path = directory / f"{audit['learner_label']}.json"
        if not state_path.exists():
            uid = audit['user_id']
            auth = httpx.get(f'{settings.SUPABASE_URL}/auth/v1/admin/users/{uid}', headers=_headers(), timeout=30)
            assert auth.status_code == 404, 'Missing private state for an existing fixture'
            for name in ('attempts', 'assessment_applications', 'review_states', 'learning_sessions', 'learner_videos', 'concept_mastery', 'learner_skill_states', 'user_language_preferences'):
                assert not _rows(_table(name).select('*').eq('user_id', uid))
            assert not _rows(_table('profiles').select('id').eq('id', uid))
            already_clean.append({'user_id': uid, 'auth_deleted': True, 'learner_rows_remaining': 0, 'verified_already_clean': True})
            continue
        user = json.loads(state_path.read_text())
        assert user['user_id'] == audit['user_id']
        user['label'] = audit['learner_label']
        user['token'] = _auth_token(user)  # Fresh session; never print it.
        proof.users.append(user)
    proof.cleanup()
    report['cleanup'] = already_clean + report['cleanup']
    report['cleanup_initial_failure'] = {'stage': 'session_revocation', 'recovered_with_fresh_fixture_authentication': True}
    for name in ('native-harness-config.json', 'runtime.json'):
        (directory / name).unlink(missing_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'cleanup': report['cleanup'], 'shared_content_delete_targets': []}), flush=True)

if __name__ == '__main__':
    main()
