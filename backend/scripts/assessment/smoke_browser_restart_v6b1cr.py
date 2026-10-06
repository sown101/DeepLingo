"""Guarded, disposable hosted-development React process-restart fixture.

Owns only two temporary learners and its own API/gateway processes. The public
JSON report has IDs/digests, never credentials or raw learner responses.
"""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading

import httpx

from smoke_android_product_loop import _rows, _table
from smoke_immutable_attempt_v6b1c import Proof, ROOT, PREFIX, settings


REPORT = ROOT / 'docs/architecture/backend/react-browser-restart-live-v6b1cr.json'
SHARED_TABLES = ('videos', 'video_transcripts', 'transcript_segments', 'concepts', 'learning_objects')


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def shared_fingerprint():
    return {
        name: {'count': len(rows), 'sha256': fingerprint(rows)}
        for name in SHARED_TABLES
        for rows in [sorted(_rows(_table(name).select('*')), key=lambda row: str(row.get('id')))]
    }


def main():
    proof = Proof()  # Validates exact development project + seeding authorization.
    proof.report['round'] = '6B-1C-R'
    proof.report['expected_project'] = 'sqlcckgdfxyrepqawahn'
    server = None
    shared_before = shared_fingerprint()
    try:
        proof.start_api(18101)
        for label in ('browser_a', 'browser_b'):
            proof.create_user(label)
        config = {
            'DEEPLINGO_API_BASE_URL': f'http://127.0.0.1:18103{PREFIX}',
            'SUPABASE_URL': settings.SUPABASE_URL,
            'SUPABASE_PUBLISHABLE_KEY': settings.SUPABASE_KEY,
        }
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
                if self.path == '/__proof':
                    command = json.loads(body) if body else {}
                    audit = None
                    if command.get('audit_key'):
                        uid = command['user_id']
                        assert uid in {user['user_id'] for user in proof.users}
                        key = command['audit_key']
                        rows = _rows(_table('attempts').select('*').eq('user_id', uid).eq('submission_id', key))
                        snapshot = proof.snapshot(next(user for user in proof.users if user['user_id'] == uid))
                        audit = {
                            'attempt_count_for_key': len(rows),
                            'attempt_id': rows[0]['id'] if len(rows) == 1 else None,
                            'raw_sha256': fingerprint(rows[0]['response_payload']) if len(rows) == 1 else None,
                            'assessments': len(snapshot['assessments']),
                            'applications': len(snapshot['applications']),
                            'review_states': [{'id': s['id'], 'version': s['version'], 'reps': s['reps'], 'lapses': s['lapses']} for s in snapshot['review_states']],
                            'review_events': len(snapshot['review_events']),
                            'snapshot_sha256': fingerprint(snapshot),
                        }
                    if 'arm_loss' in command:
                        assert command['arm_loss'] in (0, 1)
                        proof.losses = command['arm_loss']
                    if command.get('evidence'):
                        proof.report['gates'].update(command['evidence'])
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'requests': proof.requests, 'gates': proof.report['gates'], 'audit': audit}).encode())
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
                        proof.requests.append({
                            'submission_id': command['submission_id'],
                            'attempt_id': receipt['attempt']['attempt_id'],
                            'activity_id': receipt['attempt']['session_activity_id'],
                            'created': receipt['metadata']['created'],
                            'raw_sha256': fingerprint(command['raw_response']),
                            'receipt_deliberately_lost_after_commit': drop,
                        })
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
        print(json.dumps({'ready': True, 'private_runtime_directory': str(proof.directory), 'owned_api_pid': proof.processes[18101].pid}), flush=True)
        server.serve_forever()
        if not all(proof.report['gates'].get(name, {}).get('passed') is True for name in ('browser_process_restart', 'principal_isolation_after_restart')):
            raise RuntimeError('Required browser restart/isolation gate did not pass')
        if not all(proof.report['gates'].get(name, {}).get('passed') is True for name in ('browser_process_restart', 'principal_isolation_after_restart')):
            raise RuntimeError('Required browser restart/isolation gate did not pass')
    finally:
        try:
            try:
                proof.audit()
            except Exception as exc:
                proof.report['audit_error_type'] = type(exc).__name__
            proof.report['committed_receipt_gateway_records'] = proof.requests
            proof.cleanup()
            shared_after = shared_fingerprint()
            proof.report['shared_content_unchanged'] = shared_before == shared_after
            if shared_before != shared_after:
                raise RuntimeError('Shared content fingerprint changed')
            if not proof.report.get('audit_error_type') and len(proof.report.get('cleanup', [])) == 2 and all(proof.report['gates'].get(name, {}).get('passed') is True for name in ('browser_process_restart', 'principal_isolation_after_restart')):
                proof.report['verdict'] = 'PASS'
            if not proof.report.get('audit_error_type') and len(proof.report.get('cleanup', [])) == 2 and all(proof.report['gates'].get(name, {}).get('passed') is True for name in ('browser_process_restart', 'principal_isolation_after_restart')):
                proof.report['verdict'] = 'PASS'
        finally:
            for process in proof.processes.values():
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=20)
            if server:
                server.server_close()
            (proof.directory / 'runtime.json').unlink(missing_ok=True)
            REPORT.write_text(json.dumps(proof.report, indent=2), encoding='utf-8')
            print(json.dumps({'report': str(REPORT), 'cleanup_count': len(proof.report.get('cleanup', []))}), flush=True)


if __name__ == '__main__':
    main()
