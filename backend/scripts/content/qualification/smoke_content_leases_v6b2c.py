"""Explicitly authorized development-only real process/Redis/Postgres proof.

No migration or queue purge. Credentials stay in process memory. Only exclusive
manifest fixtures and child PIDs are cleaned. Stop on the first failed gate.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--authorized-development-6b2c', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--retry-only', action='store_true')
    args = parser.parse_args()
    from app.platform.config import settings
    from app.platform.supabase import supabase_service as db
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.infrastructure.repositories.content_claims import fenced_rpc
    from app.bootstrap.worker import celery_app
    from supabase import create_client
    from redis import Redis
    import httpx
    assert args.authorized_development_6b2c
    assert settings.ENVIRONMENT == 'development'
    assert urlsplit(settings.SUPABASE_URL).hostname == 'sqlcckgdfxyrepqawahn.supabase.co'
    assert settings.CONTENT_WORK_LEASE_SECONDS == 15 and settings.CONTENT_WORK_SHORT_LEASE_PROOF
    broker = Redis.from_url(settings.REDIS_URL, socket_timeout=5, socket_connect_timeout=5)
    assert broker.ping()
    assert not any(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b'list')
    assert not db.schema('v3').table('video_work_intents').select('id').execute().data
    directory = Path(tempfile.mkdtemp(prefix='deeplingo-v6b2c-'))
    evidence = {'project_ref': 'sqlcckgdfxyrepqawahn', 'lease_seconds': 15,
                'runtime_directory': str(directory), 'gates': {}, 'cases': {}, 'processes': []}
    videos, concepts, processes, streams = [], set(), [], []
    user_id = token = None
    repo = VideoWorkIntentRepository(db)

    def table(name):
        return db.schema('v3').table(name)

    def rows(name, **filters):
        query = table(name).select('*')
        for key, value in filters.items():
            query = query.eq(key, str(value))
        return query.execute().data or []

    def rpc(name, **params):
        return db.schema('v3').rpc(name, params).execute().data

    def wait(predicate, label, timeout=180):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            value = predicate()
            if value:
                return value
            time.sleep(0.5)
        raise RuntimeError('Timed out: ' + label)

    def start(label, command, case_dir=directory):
        stream = (case_dir / (label + '.log')).open('ab')
        streams.append(stream)
        process = subprocess.Popen([sys.executable, *command], cwd=Path(__file__).resolve().parents[3],
            stdout=stream, stderr=stream,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        processes.append(process)
        evidence['processes'].append({'role': label, 'pid': process.pid})
        return process

    def stop(process):
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=20)

    def fixture(label, preparation=False):
        vid, nonce = str(uuid4()), str(uuid4())
        word = 'leasetoken' + ''.join(chr(97 + int(c, 16)) for c in secrets.token_hex(12))
        table('videos').insert({'id': vid, 'source': 'youtube',
            'external_video_id': 'c' + secrets.token_hex(5), 'original_language_code': 'en',
            'title': 'Disposable 6B-2C ' + label,
            'metadata': {'fixture_round': '6B-2C', 'fixture_nonce': nonce}}).execute()
        videos.append({'id': vid, 'nonce': nonce, 'word': word})
        admitted = repo.admit(user_id=UUID(user_id), video_id=UUID(vid), action='import')
        intent = admitted.intent_id
        if preparation:
            claim = repo.claim(intent, lease_seconds=15)
            track = fenced_rpc(db, 'write_claimed_transcript_track', claim,
                p_track={'video_id': vid, 'language_code': 'en', 'source': 'caption_track',
                         'is_original': True, 'provider_metadata': {'fixture_owner': 'seed'}})
            fenced_rpc(db, 'write_claimed_transcript_segments', claim,
                p_segments=[{'transcript_id': track['id'], 'sequence_number': 1,
                    'start_ms': 0, 'end_ms': 3000,
                    'text': word + ' identifies worker seed in trusted fixture content.'}])
            _, intent = repo.complete_transcript(claim)
        return {'project_ref': 'sqlcckgdfxyrepqawahn', 'authorized_round': '6B-2C',
                'video_id': vid, 'intent_id': str(intent), 'fixture_nonce': nonce,
                'word': word, 'lease_seconds': 15,
                'broker_fingerprint': hashlib.sha256(settings.REDIS_URL.encode()).hexdigest()}

    def snapshot(config):
        vid = config['video_id']
        video = rows('videos', id=vid)[0]
        tracks = rows('video_transcripts', video_id=vid)
        segments = [s for t in tracks for s in rows('transcript_segments', transcript_id=t['id'])]
        romans = [r for s in segments for r in rows('segment_romanizations', transcript_segment_id=s['id'])]
        objects = rows('learning_objects', video_id=vid)
        concepts.update(o['concept_id'] for o in objects)
        cs = [c for cid in sorted({o['concept_id'] for o in objects}) for c in rows('concepts', id=cid)]
        links = [l for c in cs for l in rows('concept_dictionary_links', concept_id=c['id'])]
        intents = rows('video_work_intents', video_id=vid)
        for i in intents:
            value = i.pop('claim_token', None)
            i['token_fingerprint'] = hashlib.sha256(UUID(value).bytes).hexdigest()[:16] if value else None
        business = {'video': video, 'tracks': tracks, 'segments': segments, 'romanizations': romans,
                    'objects': objects, 'concepts': cs, 'links': links, 'intents': intents}
        return {'at': datetime.now(UTC).isoformat(), 'rows': business,
                'hash': hashlib.sha256(json.dumps(business, sort_keys=True).encode()).hexdigest(),
                'counts': {k: len(v) for k, v in business.items() if isinstance(v, list)}}

    def actor_events(case_dir):
        result = []
        for path in case_dir.glob('events-*.jsonl'):
            for line in path.read_text(encoding='utf-8').splitlines():
                try:
                    result.append(json.loads(line))
                except ValueError:
                    pass
        return result

    try:
        api = start('api', ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '18223', '--log-level', 'warning'])
        def healthy():
            try:
                return httpx.get('http://127.0.0.1:18223/health', timeout=2).status_code == 200
            except httpx.HTTPError:
                return False
        wait(healthy, 'FastAPI startup', 40)
        password = secrets.token_hex(24)
        email = 'deeplingo.v6b2c.' + secrets.token_hex(10) + '@example.invalid'
        user_id = db.auth.admin.create_user({'email': email, 'password': password, 'email_confirm': True}).user.id
        auth_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        token = auth_client.auth.sign_in_with_password({'email': email, 'password': password}).session.access_token
        response = httpx.post('http://127.0.0.1:18223/api/v1/v3/learner/me/initialize',
            headers={'Authorization': 'Bearer ' + token},
            json={'language_codes': ['en'], 'create_profile': True}, timeout=30)
        assert response.status_code == 200, response.status_code

        config = fixture('concurrent')
        barrier = threading.Barrier(2)
        def concurrent(_):
            client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
            barrier.wait(timeout=10)
            return VideoWorkIntentRepository(client).claim(UUID(config['intent_id']), lease_seconds=15)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(concurrent, range(2)))
        assert sum(c is not None for c in claims) == 1
        state = snapshot(config)
        assert state['rows']['intents'][0]['claim_epoch'] == 1
        evidence['gates']['concurrent_claim'] = state
        print('PASS hosted concurrent claim: exactly one owner', flush=True)
        # No Beat exists yet: allow real DB-clock expiry, then race two recoverers.
        lease = datetime.fromisoformat(state['rows']['intents'][0]['lease_expires_at'])
        wait(lambda: datetime.now(UTC) > lease, 'natural lease expiry', 30)
        barrier = threading.Barrier(2)
        def recover(_):
            client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
            barrier.wait(timeout=10)
            return VideoWorkIntentRepository(client).recover_expired()
        with ThreadPoolExecutor(max_workers=2) as pool:
            recovered = list(pool.map(recover, range(2)))
        assert sum(recovered) == 1
        state = snapshot(config)
        assert state['rows']['intents'][0]['recovery_count'] == 1
        assert state['rows']['intents'][0]['generation'] == 1
        evidence['gates']['concurrent_recovery'] = {'results': recovered, 'state': state}
        # Finish this exclusive concurrency fixture; it is not an automatic-recovery gate.
        claim = repo.claim(UUID(config['intent_id']), lease_seconds=15)
        repo.fail_claim(claim, failure_code='processing_failed', retryable=False)
        from app.modules.content.domain.work_claims import StaleContentClaim
        old_claim = next(c for c in claims if c is not None)
        before_stale = snapshot(config)
        stale_checks = []
        for name, payload in {
            'write_claimed_transcript_track': {'p_track': {}},
            'write_claimed_transcript_segments': {'p_segments': []},
            'write_claimed_segment_romanizations': {'p_romanizations': []},
            'complete_claimed_transcript': {},
            'fail_claimed_content_work': {'p_failure_code': 'processing_failed',
                'p_retryable': False, 'p_retry_delay': None},
        }.items():
            try:
                fenced_rpc(db, name, old_claim, **payload)
            except StaleContentClaim:
                stale_checks.append({'rpc': name, 'sqlstate': 'DL001'})
            else:
                raise RuntimeError('Stale transcript RPC accepted')
        assert snapshot(config)['hash'] == before_stale['hash']
        evidence['gates']['transcript_stale_surfaces'] = stale_checks
        print('PASS hosted two-recoverer race: exactly one recovery', flush=True)

        cases = [
            ('death_transcript', False, 'after_claim_death', None),
            ('death_preparation', True, 'after_claim_death', None),
            ('stale_success_transcript', False, 'before_write_pause', 'write_claimed_transcript_segments'),
            ('stale_failure_transcript', False, 'late_failure_pause', 'write_claimed_transcript_segments'),
            ('stale_success_preparation', True, 'before_write_pause', 'enrich_claimed_occurrence'),
            ('stale_failure_preparation', True, 'late_failure_pause', 'enrich_claimed_occurrence')]
        for label, preparation, fault, fault_rpc in ([] if args.retry_only else cases):
            config = fixture(label, preparation)
            config.update(fault=fault, fault_rpc=fault_rpc)
            case_dir = directory / label
            case_dir.mkdir()
            path = case_dir / 'config.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            a = start(label + '-A', ['scripts/content/qualification/content_lease_fault_harness_v6b2c.py', 'worker', 'A', str(path)], case_dir)
            wait(lambda: any(e['kind'] == 'actor_started' for e in actor_events(case_dir)), 'A startup', 40)
            task = ('deeplingo.prepare_video_learning_content' if preparation else 'deeplingo.process_prepared_video_v3')
            task_id = celery_app.send_task(task, args=[config['intent_id']]).id
            wait(lambda: any(e['kind'] == 'fault_reached' for e in actor_events(case_dir)), label + ' fault', 50)
            claimed = snapshot(config)
            assert next(i for i in claimed['rows']['intents'] if i['id'] == config['intent_id'])['state'] == 'running'
            if fault.endswith('death'):
                wait(lambda: a.poll() is not None, 'actual A process death', 15)
                assert a.returncode == 86
            b = start(label + '-B', ['scripts/content/qualification/content_lease_fault_harness_v6b2c.py', 'worker', 'B', str(path)], case_dir)
            wait(lambda: len([e for e in actor_events(case_dir) if e['kind'] == 'actor_started']) >= 2, 'B startup', 40)
            # Real duplicate deliveries while A owns: B must not acquire ownership.
            duplicates = [celery_app.send_task(task, args=[config['intent_id']]).id for _ in range(2)]
            beat = start(label + '-beat', ['scripts/content/qualification/content_lease_fault_harness_v6b2c.py', 'beat', 'B', str(path)], case_dir)
            def terminal():
                state = snapshot(config)
                return state if state['rows']['video']['learning_status'] == 'ready' else None
            winner = wait(terminal, label + ' Beat recovery and terminal', 200)
            owned = next(i for i in winner['rows']['intents'] if i['id'] == config['intent_id'])
            assert owned['claim_epoch'] == 2 and owned['recovery_count'] == 1 and owned['generation'] == 1
            assert winner['counts']['tracks'] == winner['counts']['segments'] == winner['counts']['objects'] == 1
            assert len([i for i in winner['rows']['intents'] if i['stage'] == 'learning_preparation']) == 1
            if not fault.endswith('death'):
                (case_dir / 'release-A').touch()
                wait(lambda: any(e['kind'] == 'stale_write_rejected' for e in actor_events(case_dir)), 'stale rejection', 30)
                time.sleep(2)
                after = snapshot(config)
                assert winner['hash'] == after['hash'], 'Authoritative intermediate data changed after stale A resume'
            else:
                after = snapshot(config)
            evidence['cases'][label] = {'config': config, 'task_id': task_id, 'duplicate_task_ids': duplicates,
                'claimed': claimed, 'winner': winner, 'after_stale_resume': after,
                'events': actor_events(case_dir), 'a_exit_code': a.poll()}
            stop(beat)
            stop(a)
            stop(b)
            print('PASS ' + label, flush=True)
        if args.retry_only:
            config = fixture('celery_retry')
            config.update(fault='retry_once')
            case_dir = directory / 'celery_retry'
            case_dir.mkdir()
            path = case_dir / 'config.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            a = start('retry-A', ['scripts/content/qualification/content_lease_fault_harness_v6b2c.py', 'worker', 'A', str(path)], case_dir)
            wait(lambda: any(e['kind'] == 'actor_started' for e in actor_events(case_dir)), 'retry A startup', 40)
            task_id = celery_app.send_task('deeplingo.process_prepared_video_v3', args=[config['intent_id']]).id
            wait(lambda: any(e['kind'] == 'retry_fault' for e in actor_events(case_dir)), 'retry fault', 40)
            def pending_retry():
                state = snapshot(config)
                intent = state['rows']['intents'][0]
                return state if intent['state'] == 'pending' and intent['claim_epoch'] == 1 else None
            pending = wait(pending_retry, 'durable retry transition', 20)
            def retry_terminal():
                state = snapshot(config)
                return state if state['rows']['video']['learning_status'] == 'ready' else None
            terminal = wait(retry_terminal, 'real Celery countdown retry', 160)
            claims = [e for e in actor_events(case_dir) if e['kind'] == 'claim' and e['intent_id'] == config['intent_id']]
            assert [e['epoch'] for e in claims] == [1, 2]
            assert claims[0]['token_fingerprint'] != claims[1]['token_fingerprint']
            intent = next(i for i in terminal['rows']['intents'] if i['id'] == config['intent_id'])
            assert intent['generation'] == 1 and intent['recovery_count'] == 0
            starts = [e for e in actor_events(case_dir) if e['kind'] == 'task_started' and e['task_id'] == task_id]
            assert [e['retries'] for e in starts] == [0, 1]
            evidence['gates']['celery_retry'] = {'task_id': task_id, 'pending': pending,
                'terminal': terminal, 'events': actor_events(case_dir)}
            print('PASS real Celery retry: same task ID, new claim, same generation', flush=True)
        evidence['verdict'] = 'PASS' if args.retry_only else 'PASS_WITH_OPEN_DEBT'
    except Exception as exc:
        evidence['verdict'] = 'BLOCKED'
        evidence['failure'] = {'type': type(exc).__name__, 'code': getattr(exc, 'code', None),
                               'message': str(exc)[:500]}
        print(json.dumps(evidence['failure']), flush=True)
    finally:
        for process in reversed(processes):
            stop(process)
        evidence['audit_before_cleanup'] = []
        for fixture_row in videos:
            vid = fixture_row['id']
            evidence['audit_before_cleanup'].append(snapshot({'video_id': vid}))
            persisted = rows('videos', id=vid)
            assert persisted[0]['metadata'].get('fixture_nonce') == fixture_row['nonce']
            assert all(r['user_id'] == user_id for r in rows('learner_videos', video_id=vid))
            table('learning_objects').delete().eq('video_id', vid).execute()
            table('videos').delete().eq('id', vid).execute()
        words = {v['word'] for v in videos}
        for cid in concepts:
            assert not rows('learning_objects', concept_id=cid)
            assert rows('concepts', id=cid)[0]['normalized_text'] in words
            table('concepts').delete().eq('id', cid).execute()
        if token:
            auth_client.auth.sign_out()
        if user_id:
            db.auth.admin.delete_user(user_id)
        assert all(not rows('videos', id=v['id']) and not rows('video_work_intents', video_id=v['id']) for v in videos)
        assert not user_id or not rows('profiles', id=user_id)
        evidence['cleanup'] = {'verified': True, 'video_ids': [v['id'] for v in videos],
            'user_ids': [user_id] if user_id else [], 'concept_ids': sorted(concepts),
            'only_owned_processes_stopped': True}
        args.output.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
        for stream in streams:
            stream.close()
        print(json.dumps({'verdict': evidence['verdict'], 'cleanup': True, 'evidence': str(args.output)}), flush=True)


if __name__ == '__main__':
    main()
