"""Post-restart grading replay, principal/grant checks and redacted state audit."""
import json
from pathlib import Path
import sys
import httpx
from smoke_immutable_attempt_v6b1c import Proof, digest, settings
from smoke_android_product_loop import _guard, _table, _rows
from smoke_learning_session_ui_v6a8 import _auth_token

def main():
    _guard()
    directory = Path(sys.argv[1])
    runtime = json.loads((directory / 'runtime.json').read_text())
    a = next(u for u in runtime['users'] if u['label'] == 'android')
    b = next(u for u in runtime['users'] if u['label'] == 'account_b')
    gates = httpx.get('http://127.0.0.1:18103/__proof').json()['gates']
    native = gates['android_real_process_death_reconciliation']
    token_a, token_b = _auth_token(a), _auth_token(b)
    activity = _rows(_table('attempts').select('activity_id').eq('id', native['attempt_id']).eq('user_id', a['user_id']))[0]['activity_id']
    base = 'http://127.0.0.1:18101/api/v1/v3'
    path = f'/learner/me/session-activities/{activity}/attempts'
    payload = {'submission_id': native['submission_id'], 'raw_response': {'text': 'v6b1c native Android learner input'}}
    before = Proof.snapshot(None, a)
    with httpx.Client(timeout=60) as client:
        headers = {'Authorization': f'Bearer {token_a}'}
        reused = client.post(base + path, headers=headers, json=payload)
        assert reused.status_code == 200 and reused.json()['attempt']['attempt_id'] == native['attempt_id']
        assert reused.json()['metadata']['created'] is False
        conflict = client.post(base + path, headers=headers, json=dict(payload, raw_response={'text': 'changed after native grading'}))
        assert conflict.status_code == 409
        assessment = client.post(base + f"/learner/me/attempts/{native['attempt_id']}/assess", headers=headers, json={})
        assert assessment.status_code == 200
        foreign = client.post(base + path, headers={'Authorization': f'Bearer {token_b}'}, json=payload)
        assert foreign.status_code == 404
        rpc = client.post(f'{settings.SUPABASE_URL}/rest/v1/rpc/create_or_reconcile_attempt', headers={'apikey': settings.SUPABASE_KEY, 'Authorization': f'Bearer {token_a}', 'Content-Profile': 'v3'}, json={'p_user_id': a['user_id'], 'p_activity_id': activity, 'p_submission_id': native['submission_id'], 'p_response_payload': payload['raw_response']})
        assert rpc.status_code == 403
    try:
        _table('attempts').insert({'activity_id': activity, 'user_id': a['user_id'], 'attempt_number': 99, 'status': 'submitted', 'response_payload': {'text': 'unkeyed insert forbidden'}, 'submission_id': None}).execute()
        raise AssertionError('Unkeyed insert allowed')
    except Exception as exc:
        assert getattr(exc, 'code', '') == '23502'
    after = Proof.snapshot(None, a)
    assert digest(before) == digest(after)
    evidence = {'native_post_grading_replay': {'same_payload_http': 200, 'changed_payload_http': 409, 'foreign_principal_http': 404, 'authenticated_direct_rpc_http': 403, 'unkeyed_insert_sqlstate': '23502', 'before_sha256': digest(before), 'after_sha256': digest(after), 'attempt_assessment_application_event_fsrs_unchanged': True}}
    state_audit = []
    for user in runtime['users']:
        snapshot = Proof.snapshot(None, user)
        state_audit.append({'user_id': user['user_id'], 'label': user['label'], 'counts': {key: len(rows) for key, rows in snapshot.items()}, 'review_states': [{key: row.get(key) for key in ('id', 'concept_id', 'review_mode', 'fsrs_state', 'version', 'reps', 'lapses', 'due_at', 'last_reviewed_at')} for row in snapshot['review_states']]})
    evidence['version_state_audit_before_cleanup'] = state_audit
    response = httpx.post('http://127.0.0.1:18103/__proof', json={'evidence': evidence}, timeout=30)
    assert response.status_code == 200
    for token in (token_a, token_b):
        revoked = httpx.post(f'{settings.SUPABASE_URL}/auth/v1/logout?scope=global', headers={'apikey': settings.SUPABASE_KEY, 'Authorization': f'Bearer {token}'}, timeout=30)
        assert revoked.status_code in (200, 204)
    print(json.dumps({'post_restart_grading_replay': 'PASS', 'principal_and_rpc_grants': 'PASS', 'audit': state_audit}), flush=True)

if __name__ == '__main__':
    main()
