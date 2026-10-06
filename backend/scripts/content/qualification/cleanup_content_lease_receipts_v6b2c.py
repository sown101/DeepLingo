"""Exact-manifest receipt drain after authorized 6B-2C fixture deletion.

Restore only known task IDs, then let production workers return not_claimed for
deleted intents. Never purge, delete arbitrary Redis keys or change ACK policy.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--actor', type=Path)
    args = parser.parse_args()
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from redis import Redis
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    assert settings.ENVIRONMENT == 'development'
    assert urlsplit(settings.SUPABASE_URL).hostname == 'sqlcckgdfxyrepqawahn.supabase.co'
    assert hashlib.sha256(settings.REDIS_URL.encode()).hexdigest() == 'a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe'
    root = Path(__file__).resolve().parents[3] / 'docs/architecture/backend'
    proof = json.loads((root / 'content-worker-lease-fencing-live-attempt2-v6b2c.json').read_text())
    allowed = {case['task_id']: case['config']['intent_id'] for case in proof['cases'].values()}
    assert proof['cleanup']['verified']
    if args.actor:
        config = json.loads(args.actor.read_text())
        assert config['allowed'] == allowed
        from celery.signals import task_prerun, task_postrun

        @task_prerun.connect(weak=False)
        def before(task_id=None, task=None, args=None, **kwargs):
            assert task_id in allowed and args == [allowed[task_id]]

        @task_postrun.connect(weak=False)
        def after(task_id=None, retval=None, **kwargs):
            if task_id in allowed:
                with args_actor_events.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps({'task_id': task_id, 'result': retval}) + '\n')
        args_actor_events = args.actor.parent / 'consumed.jsonl'
        celery_app.worker_main(['worker', '--pool=solo', '--concurrency=1',
            '--hostname=v6b2c-cleanup@%h', '--loglevel=WARNING'])
        return
    broker = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=5, socket_timeout=5)
    assert not any(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b'list')
    candidates = []
    for tag, raw in broker.hgetall('unacked').items():
        envelope, _, routing = json.loads(raw)
        item = message(json.dumps(envelope))
        assert item['task'] in {'deeplingo.process_prepared_video_v3', 'deeplingo.prepare_video_learning_content'}
        assert item['id'] in allowed and item['content_uuid_args'] == [allowed[item['id']]]
        assert not db.schema('v3').table('video_work_intents').select('id').eq('id', allowed[item['id']]).execute().data
        candidates.append({'tag': tag.decode(), 'routing_key': routing, **item})
    assert len(candidates) <= len(allowed)
    directory = Path(tempfile.mkdtemp(prefix='deeplingo-v6b2c-cleanup-'))
    config = directory / 'config.json'
    config.write_text(json.dumps({'allowed': allowed}))
    process = None
    with (directory / 'worker.log').open('ab') as stream:
        try:
            with celery_app.connection_for_write() as connection:
                channel = connection.channel()
                for item in candidates:
                    channel.qos.restore_by_tag(item['tag'])
                channel.close()
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--actor', str(config)],
                stdout=stream, stderr=stream,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            expected = {item['id'] for item in candidates}
            consumed = {}
            until = time.monotonic() + 75
            while time.monotonic() < until:
                path = directory / 'consumed.jsonl'
                if path.exists():
                    for line in path.read_text().splitlines():
                        row = json.loads(line)
                        consumed[row['task_id']] = row['result']
                if set(consumed) == expected:
                    break
                time.sleep(0.5)
            assert set(consumed) == expected
            assert all(result['status'] == 'not_claimed' for result in consumed.values())
            assert broker.hlen('unacked') == 0 and broker.llen('celery') == 0
            evidence = {'restored_exact_receipts': candidates, 'consumed': consumed,
                'queued': 0, 'unacked': 0, 'purge': False, 'worker_pid': process.pid,
                'global_ack_visibility_policy_changed': False}
            (root / 'content-worker-lease-fencing-broker-cleanup-v6b2c.json').write_text(json.dumps(evidence, indent=2))
            print(json.dumps(evidence), flush=True)
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=20)


if __name__ == '__main__':
    main()
