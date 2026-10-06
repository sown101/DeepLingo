"""Authorized development-only live proof; no shared-content writes or cleanup.

The private runtime directory contains disposable credentials. Only the redacted
report is suitable for publication. Two independent API processes exercise real
PostgreSQL contention; the gateway can discard a receipt only AFTER commit.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.platform.config import settings
from smoke_android_product_loop import _guard, _headers, _rows, _table, setup
from smoke_learning_session_ui_v6a8 import _auth_token, _prepare_library_item

PREFIX = '/api/v1/v3'
REPORT = ROOT / 'docs/architecture/backend/immutable-attempt-live-v6b1c.json'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class Proof:
    def __init__(self):
        _guard()
        if settings.ENVIRONMENT != 'development' or settings.SUPABASE_URL.rstrip('/') != 'https://sqlcckgdfxyrepqawahn.supabase.co':
            raise RuntimeError('Unauthorized environment/project')
        self.directory = Path(tempfile.mkdtemp(prefix='deeplingo-v6b1c-'))
        self.users = []
        self.processes = {}
        self.losses = 0
        self.lock = threading.Lock()
        self.requests = []
        self.report = {'project_ref': 'sqlcckgdfxyrepqawahn', 'environment': 'development', 'gates': {}}

    def start_api(self, port):
        env = dict(os.environ, BACKEND_CORS_ORIGINS='http://127.0.0.1:18104')
        log = (self.directory / f'api-{port}.log').open('ab')
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'], cwd=ROOT, env=env, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        self.processes[port] = process
        for _ in range(80):
            if process.poll() is not None:
                raise RuntimeError('Owned API process exited during startup')
            try:
                if httpx.get(f'http://127.0.0.1:{port}/docs', timeout=2).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(.5)
        raise RuntimeError('API readiness timeout')

    def api(self, user, method, path, payload=None, port=18101):
        with httpx.Client(timeout=120) as client:
            return client.request(method, f'http://127.0.0.1:{port}{PREFIX}{path}', headers={'Authorization': f"Bearer {user['token']}"}, json=payload)

    def expect(self, response, status=200):
        if response.status_code != status:
            raise RuntimeError(f'Live API HTTP {response.status_code}; expected {status}')
        return response.json()

    def create_user(self, label):
        path = self.directory / f'{label}.json'
        setup(path)
        user = json.loads(path.read_text())
        self.users.append(user)  # Register cleanup BEFORE subsequent calls.
        user['label'] = label
        user['token'] = _auth_token(user)
        item = _prepare_library_item(user, f'http://127.0.0.1:18101{PREFIX}', user['token'])
        user['library_item_id'] = item['library_item_id']
        path.write_text(json.dumps(user))
        return user

    def snapshot(self, user):
        uid = user['user_id']
        attempts = _rows(_table('attempts').select('*').eq('user_id', uid))
        ids = [x['id'] for x in attempts]
        assessments = _rows(_table('assessments').select('*').in_('attempt_id', ids)) if ids else []
        states = _rows(_table('review_states').select('*').eq('user_id', uid))
        sids = [x['id'] for x in states]
        return {'attempts': attempts, 'assessments': assessments,
                'applications': _rows(_table('assessment_applications').select('*').eq('user_id', uid)),
                'review_states': states,
                'review_events': _rows(_table('review_events').select('*').in_('review_state_id', sids)) if sids else []}

    def concurrency(self, user):
        start = self.expect(self.api(user, 'POST', f"/learner/me/library/videos/{user['library_item_id']}/learning-sessions", {}))
        nxt = self.expect(self.api(user, 'GET', f"/learner/me/video-learning-sessions/{start['session_id']}/next"))
        activity = nxt['current_activity']['activity']['session_activity_id']
        path = f'/learner/me/session-activities/{activity}/attempts'
        results = []
        for different in (False, True):
            key = str(uuid4())
            barrier = threading.Barrier(2)
            def send(index):
                payload = {'submission_id': key, 'raw_response': {'text': f'v6b1c input {index if different else 0}'}}
                barrier.wait(timeout=10)
                began = time.monotonic_ns()
                response = self.api(user, 'POST', path, payload, port=18101 + index)
                ended = time.monotonic_ns()
                return response, began, ended, payload
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(send, i) for i in range(2)]
                pair = [f.result() for f in futures]
            assert max(x[1] for x in pair) < min(x[2] for x in pair), 'Requests did not overlap'
            statuses = sorted(x[0].status_code for x in pair)
            assert statuses == ([200, 409] if different else [200, 200]), statuses
            wins = [x for x in pair if x[0].status_code == 200]
            receipts = [x[0].json()['attempt']['attempt_id'] for x in wins]
            assert len(set(receipts)) == 1
            rows = _rows(_table('attempts').select('*').eq('user_id', user['user_id']).eq('submission_id', key))
            assert len(rows) == 1 and rows[0]['id'] == receipts[0]
            assert rows[0]['response_payload'] == wins[0][3]['raw_response']
            if different:
                assert next(x for x in pair if x[0].status_code == 409)[0].json()['detail'] == 'submission_conflict'
            original = rows[0]
            graded = self.expect(self.api(user, 'POST', f'/learner/me/attempts/{receipts[0]}/assess', {}))
            before = self.snapshot(user)
            retry = self.expect(self.api(user, 'POST', path, wins[0][3]))
            assert retry['attempt']['attempt_id'] == receipts[0] and retry['metadata']['created'] is False
            changed = dict(wins[0][3], raw_response={'text': 'changed after grading'})
            assert self.api(user, 'POST', path, changed).status_code == 409
            self.expect(self.api(user, 'POST', f'/learner/me/attempts/{receipts[0]}/assess', {}))
            after = self.snapshot(user)
            assert digest(before) == digest(after), 'Assessment replay changed durable state'
            assert next(x for x in after['attempts'] if x['id'] == receipts[0]) == original
            try:
                _table('attempts').update({'response_payload': {'text': 'forbidden overwrite'}}).eq('id', receipts[0]).eq('user_id', user['user_id']).execute()
                raise AssertionError('Immutability trigger did not reject update')
            except Exception as exc:
                assert getattr(exc, 'code', '') == '23514', type(exc).__name__
            results.append({'case': 'conflicting_payload' if different else 'identical_payload', 'submission_id': key, 'attempt_id': receipts[0], 'durable_attempt_count': 1, 'http_statuses': statuses, 'requests_overlap': True, 'request_intervals_ns': [[x[1], x[2]] for x in pair], 'post_grading_snapshot_sha256': digest(before), 'retry_snapshot_unchanged': True, 'direct_update_sqlstate': '23514', 'feedback_status': graded['status']})
        self.report['gates']['postgresql_concurrency_and_graded_immutability'] = results

    def audit(self):
        audits = []
        for user in self.users:
            snapshot = self.snapshot(user)
            attempts = snapshot['attempts']
            assert len({x['submission_id'] for x in attempts}) == len(attempts)
            assert len({x['attempt_id'] for x in snapshot['assessments']}) == len(snapshot['assessments'])
            assert len({x['assessment_id'] for x in snapshot['applications']}) == len(snapshot['applications'])
            assert len({x['assessment_id'] for x in snapshot['review_events']}) == len(snapshot['review_events'])
            fields = {'attempts': ('id', 'activity_id', 'submission_id', 'attempt_number'), 'assessments': ('id', 'attempt_id'), 'applications': ('id', 'assessment_id', 'attempt_id', 'status'), 'review_states': ('id', 'concept_id', 'version', 'fsrs_state', 'reps', 'lapses', 'due_at', 'last_reviewed_at'), 'review_events': ('id', 'assessment_id', 'attempt_id', 'review_state_id')}
            audits.append({'learner_label': user['label'], 'user_id': user['user_id'], 'rows': {k: [{field: row.get(field) for field in fields[k]} for row in rows] for k, rows in snapshot.items()}, 'no_duplicates': True, 'snapshot_sha256': digest(snapshot)})
        self.report['persistence_audit_before_cleanup'] = audits

    def cleanup(self):
        results = []
        for user in self.users:
            uid = user['user_id']
            # A long proof can outlive its initial access token. Reauthenticate
            # only this registered fixture before session revocation/cleanup.
            cleanup_token = _auth_token(user)
            signed_out = httpx.post(f'{settings.SUPABASE_URL}/auth/v1/logout?scope=global', headers={'apikey': settings.SUPABASE_KEY, 'Authorization': f'Bearer {cleanup_token}'}, timeout=30)
            if signed_out.status_code not in (200, 204, 401):
                raise RuntimeError('Fixture session revocation failed')
            # All these rows are scoped to this task-created learner. Cascades
            # remove Assessment/Event links; no content table is a delete target.
            for name in ('assessment_applications', 'review_materializations', 'attempts', 'learning_sessions', 'review_states', 'concept_mastery', 'learner_skill_states', 'learner_videos', 'user_language_preferences'):
                _table(name).delete().eq('user_id', uid).execute()
            _table('profiles').delete().eq('id', uid).execute()
            deleted = httpx.delete(f'{settings.SUPABASE_URL}/auth/v1/admin/users/{uid}', headers=_headers(), timeout=30)
            assert deleted.status_code in (200, 204)
            for name in ('attempts', 'assessment_applications', 'review_states', 'learning_sessions', 'learner_videos'):
                assert not _rows(_table(name).select('*').eq('user_id', uid))
            auth_check = httpx.get(f'{settings.SUPABASE_URL}/auth/v1/admin/users/{uid}', headers=_headers(), timeout=30)
            assert auth_check.status_code == 404
            (self.directory / f"{user['label']}.json").unlink(missing_ok=True)
            results.append({'user_id': uid, 'session_revoked': True, 'auth_deleted': True, 'learner_rows_remaining': 0})
        self.report['cleanup'] = results


def main():
    proof = Proof()
    server = None
    try:
        for port in (18101, 18102):
            proof.start_api(port)
        for label in ('concurrency', 'android', 'account_b'):
            proof.create_user(label)
        proof.concurrency(proof.users[0])
        config = {'DEEPLINGO_API_BASE_URL': f'http://127.0.0.1:18103{PREFIX}', 'SUPABASE_URL': settings.SUPABASE_URL, 'SUPABASE_PUBLISHABLE_KEY': settings.SUPABASE_KEY}
        (proof.directory / 'flutter-config.json').write_text(json.dumps(config))
        (proof.directory / 'runtime.json').write_text(json.dumps({'users': proof.users, 'public_config': config}))

        class Gateway(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1:18104')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS')
                self.end_headers()

            def do_GET(self):
                self.forward()

            def do_POST(self):
                self.forward()

            def do_PUT(self):
                self.forward()

            def forward(self):
                body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                if self.path.startswith('/__proof'):
                    command = json.loads(body) if body else {}
                    if command.get('arm_loss'):
                        proof.losses = command['arm_loss']
                    if command.get('restart_backend'):
                        old = proof.processes[18101]
                        old.terminate()
                        old.wait(timeout=20)
                        proof.start_api(18101)
                        proof.report['gates']['backend_process_restart'] = {'old_pid': old.pid, 'new_pid': proof.processes[18101].pid, 'real_restart': True}
                    if command.get('evidence'):
                        proof.report['gates'].update(command['evidence'])
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'requests': proof.requests, 'gates': proof.report['gates']}).encode())
                    if command.get('finish'):
                        threading.Thread(target=server.shutdown, daemon=True).start()
                    return
                headers = {k: v for k, v in self.headers.items() if k.lower() in ('authorization', 'content-type', 'accept', 'origin')}
                response = httpx.request(self.command, f'http://127.0.0.1:18101{self.path}', headers=headers, content=body, timeout=120)
                if self.command == 'POST' and self.path.endswith('/attempts') and response.status_code == 200:
                    receipt = response.json()
                    command = json.loads(body)
                    with proof.lock:
                        drop = proof.losses > 0
                        if drop:
                            proof.losses -= 1
                        proof.requests.append({'submission_id': command['submission_id'], 'attempt_id': receipt['attempt']['attempt_id'], 'activity_id': receipt['attempt']['session_activity_id'], 'created': receipt['metadata']['created'], 'raw_sha256': digest(command['raw_response']), 'receipt_deliberately_lost_after_commit': drop})
                    if drop:
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        return
                self.send_response(response.status_code)
                self.send_header('Content-Type', response.headers.get('content-type', 'application/json'))
                self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1:18104')
                self.end_headers()
                self.wfile.write(response.content)

        server = ThreadingHTTPServer(('127.0.0.1', 18103), Gateway)
        print(json.dumps({'ready': True, 'private_runtime_directory': str(proof.directory), 'postgresql_concurrency': 'PASS', 'owned_api_pids': [p.pid for p in proof.processes.values()]}), flush=True)
        server.serve_forever()
    except Exception as exc:
        proof.report['error_type'] = type(exc).__name__
        print(json.dumps({'status': 'failed', 'error_type': type(exc).__name__, 'safe_detail': str(exc) if isinstance(exc, (AssertionError, RuntimeError)) else 'redacted', 'private_runtime_directory': str(proof.directory)}), flush=True)
        raise
    finally:
        try:
            try:
                proof.audit()
            except Exception as exc:
                proof.report['audit_error_type'] = type(exc).__name__
            proof.report['committed_receipt_gateway_records'] = proof.requests
            proof.cleanup()
            if proof.report.get('audit_error_type'):
                raise RuntimeError('Persistence audit failed; fixture cleanup still completed')
        finally:
            for process in proof.processes.values():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=20)
            if server:
                server.server_close()
            for name in ('runtime.json', 'native-harness-config.json'):
                (proof.directory / name).unlink(missing_ok=True)
            REPORT.write_text(json.dumps(proof.report, indent=2), encoding='utf-8')
            print(json.dumps({'report': str(REPORT), 'cleanup': proof.report.get('cleanup', 'FAILED')}), flush=True)


if __name__ == '__main__':
    main()
