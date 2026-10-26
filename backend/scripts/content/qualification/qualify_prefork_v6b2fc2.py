"""Linux-only isolated prefork proof. Never uses hosted credentials or broker.

Real Celery Content task entry points/repositories and existing PostgreSQL claim,
recovery, failure and terminal RPCs. A tiny loopback REST test adapter bridges the
actual Supabase SDK to an exclusive UNIX-socket PG fixture; not hosted role proof
or complete content generation certification. Deterministic services replace only
expensive content work; no production RPC/retry policy rewrite.

M2 phase C (2026-10-21): the local database now carries the CURRENT worker SQL (newest migration
definition of every claim/fencing/completion/failure/recovery function, see current_worker_schema),
and the region-preparation stage has its own gates. Fake services only: no AI call is possible
(the AI provider is `fake` and every AI key is blank).
"""
import argparse
from datetime import UTC, datetime
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
ROUND = 'M2-C'


def source_hash():
    digest = hashlib.sha256()
    for path in sorted((ROOT / 'app').rglob('*.py')):
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()


def event(directory, name, **data):
    raw = json.dumps({'at': datetime.now(UTC).isoformat(), 'pid': os.getpid(),
                      'event': name, **data}).encode() + b'\n'
    fd = os.open(str(Path(directory) / 'events.jsonl'), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)


def configure(config):
    assert sys.platform == 'linux'
    assert config['round'] == ROUND
    assert urlsplit(config['broker']).hostname == '127.0.0.1'
    assert urlsplit(config['supabase_url']).hostname == '127.0.0.1'
    # Override hosted settings BEFORE ANY application import. All HTTP goes to
    # loopback, PG uses private UNIX socket. Never read/print tokens from .env.
    os.environ.update(ENVIRONMENT='test', REDIS_URL=config['broker'],
        SUPABASE_URL=config['supabase_url'], SUPABASE_KEY='fixture.local.key',
        SUPABASE_SERVICE_ROLE_KEY='fixture.local.key',
        CONTENT_WORK_SHORT_LEASE_PROOF='true', CONTENT_WORK_LEASE_SECONDS='15',
        AI_PROVIDER='fake', AI_API_KEY='', OPENAI_API_KEY='', GEMINI_API_KEY='')


def actor(mode, manifest):
    config = json.loads(manifest.read_text())
    configure(config)
    assert config['source_sha256'] == source_hash(), 'source drift'
    event(manifest.parent, 'actor_started', mode=mode, source_sha256=source_hash())
    from app.bootstrap.worker import celery_app
    from celery.signals import after_task_publish, task_prerun, task_postrun, worker_process_init
    @after_task_publish.connect(weak=False)
    def published(headers=None, **kwargs):
        event(manifest.parent, 'published', task=headers['task'], task_id=headers['id'])
    if mode == 'beat':
        celery_app.conf.beat_schedule['reconcile-content-work-intents']['schedule'] = 2.0
        celery_app.Beat(loglevel='WARNING', schedule=str(manifest.parent / 'beat')).run()
        return

    from app.platform import supabase as database
    original = database.create_client
    def create(*args, **kwargs):
        client = original(*args, **kwargs)
        event(manifest.parent, 'client_created', owner_pid=os.getpid())
        return client
    database.create_client = create
    # Deliberate misuse test: warm parent HTTP client once. At-fork cache clearing
    # must ensure all subsequent child operations construct a new client.
    database.supabase_service.schema('v3').table('video_work_intents').select('id').limit(1).execute()
    event(manifest.parent, 'parent_client_warmed')
    from app.modules.content.worker import tasks as worker
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )

    @worker_process_init.connect(weak=False)
    def child(**kwargs):
        event(manifest.parent, 'child_started', parent=os.getppid())
    @task_prerun.connect(weak=False)
    def started(task_id=None, task=None, **kwargs):
        event(manifest.parent, 'task_started', task_id=task_id, task=task.name,
              fd_count=len(list(Path('/proc/self/fd').iterdir())))
    @task_postrun.connect(weak=False)
    def ended(task_id=None, retval=None, **kwargs):
        event(manifest.parent, 'task_finished', task_id=task_id, result=retval)

    def work(claim, client):
        case = config['cases'].get(str(claim.video_id), '')
        event(manifest.parent, 'claimed_execution', intent=str(claim.intent_id),
              stage=claim.stage, epoch=claim.epoch, generation=claim.generation,
              token_sha256=hashlib.sha256(str(claim.token).encode()).hexdigest(), case=case)
        if case.startswith('poison') or (case.startswith('hang') and claim.epoch == 1):
            # Prove HARD termination, not soft exception handling. Applies only
            # inside fixture source/provider work; killed child cannot later resume.
            signal.signal(signal.SIGUSR1, signal.SIG_IGN)
            event(manifest.parent, 'hang', intent=str(claim.intent_id), stage=claim.stage, epoch=claim.epoch)
            threading.Event().wait()
        if claim.stage == 'transcript':
            VideoWorkIntentRepository(client).complete_transcript(claim)

    class Transcript:
        def __init__(self, client, claim):
            self.client, self.claim = client, claim
        def process_video(self, *args, **kwargs):
            work(self.claim, self.client)
            return SimpleNamespace(segments=[object()])
    class Preparation:
        support_language_code = 'vi'
        def __init__(self, client, claim):
            self.client, self.claim = client, claim
        def prepare_claimed(self, *args, **kwargs):
            work(self.claim, self.client)
            return SimpleNamespace(status='ready', usable_count=1, failure_code=None)
    class RegionPreparation:
        def __init__(self, client, claim):
            self.client, self.claim = client, claim
        def prepare_claimed(self, *args, **kwargs):
            work(self.claim, self.client)
            return SimpleNamespace(status='ready', usable_count=1, failure_code=None)
    worker.build_content_ingestion_service = lambda client, claim: Transcript(client, claim)
    worker.build_learning_content_preparation_service = lambda client, claim: Preparation(client, claim)
    worker.build_region_preparation_service = lambda client, claim: RegionPreparation(client, claim)
    for task in (worker.process_prepared_video_v3, worker.prepare_video_learning_content, worker.prepare_video_region):
        task.soft_time_limit, task.time_limit = 5, 10
    celery_app.worker_main(['worker', '--pool=prefork', '--concurrency=2',
        '--prefetch-multiplier=1', '--hostname=v6b2fc2@%h', '--loglevel=WARNING'])


def literal(value):
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def serve_bridge(pg, port):
    rpc_names = {'claim_leased_content_work', 'recover_expired_content_work',
                 'complete_claimed_transcript', 'complete_claimed_preparation',
                 'record_content_work_failure', 'complete_claimed_region_preparation'}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            self.handle_request()
        def do_POST(self):
            self.handle_request()
        def do_PATCH(self):
            self.handle_request()
        def handle_request(self):
            try:
                parts = urlsplit(self.path)
                params = parse_qs(parts.query)
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or '{}')
                prefix = 'set role service_role; '
                if '/rpc/' in parts.path:
                    name = parts.path.rsplit('/', 1)[-1]
                    assert name in rpc_names
                    assert all(key.startswith('p_') and key.replace('_', '').isalnum() for key in body)
                    args = ','.join(f'{key}=>{literal(value)}' for key, value in body.items())
                    result = pg.scalar(prefix + f'select to_jsonb(v3.{name}({args}));')
                    data = json.loads(result) if result else None
                else:
                    assert parts.path == '/rest/v1/video_work_intents'
                    predicates = []
                    for key, values in params.items():
                        if key in {'select', 'order', 'limit'}:
                            continue
                        assert key in {'id', 'video_id', 'stage', 'state', 'next_dispatch_at'}
                        op, value = values[0].split('.', 1)
                        if op == 'in':
                            assert value.startswith('(') and value.endswith(')')
                            predicates.append(key + ' in (' + ','.join(literal(v) for v in value[1:-1].split(',')) + ')')
                        else:
                            assert op in {'eq', 'lte'}
                            predicates.append(key + ('=' if op == 'eq' else '<=') + literal(value))
                    where = ' and '.join(predicates) or 'true'
                    if self.command == 'PATCH':
                        assert set(body) <= {'state', 'last_dispatched_at', 'next_dispatch_at', 'updated_at'}
                        pg.sql(prefix + 'update v3.video_work_intents set ' + ','.join(k+'='+literal(v) for k,v in body.items()) + ' where '+where+';')
                        data = []
                    else:
                        limit = int(params.get('limit', ['50'])[0])
                        assert 1 <= limit <= 100
                        data = pg.data(prefix + f'select coalesce(jsonb_agg(to_jsonb(i)),\'[]\'::jsonb) from (select * from v3.video_work_intents where {where} order by created_at limit {limit}) i;')
                raw = json.dumps(data).encode()
                self.send_response(200)
            except Exception as exc:
                # Local adapter errors have no provider/credentials; never echo SQL.
                raw = json.dumps({'code': 'DL001' if 'DL001' in str(exc) else 'P0001',
                                  'message': 'isolated fixture request rejected', 'details': None, 'hint': None}).encode()
                self.send_response(400)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def proof(pg_runtime, redis_binary, output):
    assert sys.platform == 'linux'
    from scripts.content.qualification.compile_content_retry_policy_v6b2e_corrective import (
        PostgreSQL,
        NEW,
        ROOT as SOURCE,
    )
    pg = PostgreSQL(pg_runtime)
    pg.reset()
    pg.sql(NEW.read_text())  # Existing schema in disposable local cluster, not migration deployment.
    pg.sql("alter table v3.videos add external_video_id text not null default 'fixture', add title text not null default 'Fixture', add learning_object_count integer not null default 0, add learning_prepared_language_code text;")
    c = (SOURCE / 'supabase/migrations/20260930040000_content_worker_lease_fencing_v6b2c.sql').read_text()
    completion = c[c.index('create function v3.complete_claimed_transcript('):c.index('create function v3.fail_claimed_content_work(')]
    pg.sql(completion + 'grant execute on function v3.complete_claimed_transcript(uuid,uuid,bigint),v3.complete_claimed_preparation(uuid,uuid,bigint,text,integer,text,text) to service_role;')
    from scripts.content.qualification import current_worker_schema
    current_sql = current_worker_schema.apply(pg)  # newest definitions; compare fingerprints with the target DB
    directory = Path(tempfile.mkdtemp(prefix='deeplingo-prefork-proof-'))
    # Kernel chooses unused loopback ports; Redis startup fails closed on conflict.
    import socket
    def port():
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            return sock.getsockname()[1]
    broker_port, http_port = port(), port()
    config = {'round': ROUND, 'source_sha256': source_hash(), 'broker': f'redis://127.0.0.1:{broker_port}/0',
        'supabase_url': f'http://127.0.0.1:{http_port}', 'cases': {}}
    for case in ['smoke', 'hang_one', 'healthy_one', 'hang_all_a', 'hang_all_b',
                 'healthy_after', 'poison_transcript', 'poison_preparation', 'healthy_final',
                 'region_healthy', 'hang_region', 'poison_region', 'region_after']:
        config['cases'][str(uuid4())] = case
    manifest = directory / 'manifest.json'
    manifest.write_text(json.dumps(config))
    configure(config)
    from app.bootstrap.worker import celery_app
    from app.modules.content.worker import tasks as worker
    from app.platform.supabase import supabase_service as db
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.worker.dispatch import ContentWorkDispatcher
    from redis import Redis
    # Producer headers override worker defaults. Guarded proof must set both,
    # including every Beat/Content automatic redispatch and downstream handoff.
    for task in (worker.process_prepared_video_v3, worker.prepare_video_learning_content, worker.prepare_video_region):
        task.soft_time_limit, task.time_limit = 5, 10
    from app.modules.content.application.region_preparation import REGION_PREPARATION_VERSION
    client = Redis.from_url(config['broker'])
    server = serve_bridge(pg, http_port)
    processes, handles = [], []
    evidence = {'round': ROUND, 'environment': 'isolated Ubuntu WSL',
        'python': sys.version.split()[0], 'source_sha256': source_hash(),
        'scope': 'real local PG/Celery/Supabase SDK; fixture REST and deterministic work, NOT hosted',
        'runtime': str(directory), 'gates': {}, 'hosted_mutations': 0,
        'production_defaults': {'soft': 1500, 'hard': 1800, 'lease': 2100},
        'test_overrides': {'soft': 5, 'hard': 10, 'lease': 15, 'beat_seconds': 2},
        'current_worker_sql': current_sql,
        'ai': {'provider': os.environ.get('AI_PROVIDER'), 'keys_blank': not any(
            os.environ.get(k) for k in ('AI_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY'))}}
    def launch(args, name, env=None):
        handle = (directory / (name+'.log')).open('w')
        handles.append(handle)
        process = subprocess.Popen(args, cwd=ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT)
        processes.append(process)
        return process
    def events():
        p = directory / 'events.jsonl'
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []
    def wait(predicate, timeout=60):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            value = predicate()
            if value:
                return value
            time.sleep(.5)
        raise RuntimeError('isolated proof observation deadline exceeded')
    def state(intent):
        return pg.data(f'select to_jsonb(i) from v3.video_work_intents i where id={literal(intent)};')
    def snapshot(intent):
        value = state(intent)
        token = value.pop('claim_token', None)
        value['token_sha256'] = hashlib.sha256(str(token).encode()).hexdigest() if token else None
        return value
    def fixture(case, stage='transcript'):
        video = next(v for v,k in config['cases'].items() if k == case)
        intent = str(uuid4())
        processing = 'transcript_ready' if stage == 'learning_preparation' else 'pending'
        pg.sql(f"insert into v3.videos(id,processing_status) values({literal(video)},{literal(processing)}); insert into v3.video_work_intents(id,video_id,stage,generation) values({literal(intent)},{literal(video)},{literal(stage)},1);")
        return intent
    def region_fixture(case):
        video = next(v for v,k in config['cases'].items() if k == case)
        intent, transcript, segment, region = (str(uuid4()) for _ in range(4))
        pg.sql(f"insert into v3.videos(id,processing_status) values({literal(video)},'transcript_ready'); "
               f"insert into v3.video_transcripts(id,video_id) values({literal(transcript)},{literal(video)}); "
               f"insert into v3.transcript_segments(id,transcript_id,sequence_number) values({literal(segment)},{literal(transcript)},1); "
               f"insert into v3.video_region_preparations(id,video_id,transcript_id,start_segment_id,end_segment_id,"
               f"start_sequence,end_sequence,support_language_code,preparation_version) values({literal(region)},"
               f"{literal(video)},{literal(transcript)},{literal(segment)},{literal(segment)},1,1,'vi',"
               f"{literal(REGION_PREPARATION_VERSION)}); "
               f"insert into v3.video_work_intents(id,video_id,stage,generation,region_preparation_id) values("
               f"{literal(intent)},{literal(video)},'region_preparation',1,{literal(region)});")
        return intent
    def region_row(intent):
        return pg.data(f"select to_jsonb(r) - 'transcript_id' - 'start_segment_id' - 'end_segment_id' "
                       f"from v3.video_region_preparations r join v3.video_work_intents i on i.region_preparation_id = r.id "
                       f"where i.id={literal(intent)};")
    def dispatch(intent):
        return ContentWorkDispatcher(VideoWorkIntentRepository(db)).dispatch(__import__('uuid').UUID(intent))
    def complete(intent, timeout=180):
        return wait(lambda: state(intent)['state'] == 'completed', timeout)
    def hung(intent):
        return wait(lambda: next((e for e in events() if e['event']=='hang' and e['intent']==intent), None))
    def children():
        return [e['pid'] for e in events() if e['event']=='child_started']
    def alive(pid):
        return Path('/proc') .joinpath(str(pid)).exists()
    try:
        requested = Path(redis_binary)
        binary = requested.resolve()
        assert str(binary).startswith('/tmp/deeplingo-prefork-redis.') and requested.name == 'redis-server'
        library = binary.parents[2] / 'usr/lib/x86_64-linux-gnu'
        redis_process = launch([str(requested), '--bind', '127.0.0.1', '--port', str(broker_port),
            '--save', '', '--appendonly', 'no', '--dir', str(directory)], 'redis',
            os.environ | {'LD_LIBRARY_PATH': str(library)})
        wait(lambda: redis_process.poll() is None and _ping(client))
        parent = launch([sys.executable, '-m', 'scripts.content.qualification.qualify_prefork_v6b2fc2',
                         '--mode', 'worker', '--manifest', str(manifest)], 'worker')
        wait(lambda: len(children()) == 2)
        inspect = celery_app.control.inspect(timeout=2)
        stats = wait(lambda: inspect.stats())
        evidence['worker_stats'] = stats
        assert next(iter(stats.values()))['pool']['implementation']=='celery.concurrency.prefork:TaskPool'
        smoke = fixture('smoke')
        assert dispatch(smoke)
        complete(smoke)
        evidence['gates']['P0'] = {'status': 'PASS', 'parent': parent.pid, 'initial_children': children(), 'intent': snapshot(smoke)}
        print('P0 PASS', flush=True)
        one = fixture('hang_one')
        healthy = fixture('healthy_one')
        assert dispatch(one)
        first = hung(one)
        assert dispatch(healthy)
        complete(healthy, 8)
        wait(lambda: not alive(first['pid']))
        wait(lambda: len(children()) >= 3)
        assert parent.poll() is None
        evidence['gates']['P1'] = {'status': 'PASS', 'hang': first, 'children_after': children(), 'healthy': snapshot(healthy)}
        print('P1 PASS', flush=True)
        # M2-C: Beat is started and seen ticking BEFORE both children hang. Its start-up (importing the
        # app) once fell inside the 10 s hang window, so the receipt reached a fresh child instead of
        # being observed reserved under starvation; the gate itself is unchanged.
        beat = launch([sys.executable, '-m', 'scripts.content.qualification.qualify_prefork_v6b2fc2',
                       '--mode', 'beat', '--manifest', str(manifest)], 'beat')
        wait(lambda: any(e['event'] == 'published' and e.get('task') == 'deeplingo.reconcile_content_work_intents'
                         for e in events()), 120)
        a, b = fixture('hang_all_a'), fixture('hang_all_b', 'learning_preparation')
        assert dispatch(a) and dispatch(b)
        ah, bh = hung(a), hung(b)
        reserved = wait(lambda: [r for rows in (inspect.reserved() or {}).values() for r in rows
                                if r['name']=='deeplingo.reconcile_content_work_intents'], 8)
        evidence['reserved_under_starvation'] = reserved
        # Early ACK: hung Content tasks are NOT durable transport receipts.
        evidence['active_under_starvation'] = inspect.active()
        wait(lambda: not alive(ah['pid']) and not alive(bh['pid']))
        assert parent.poll() is None
        complete(a, 180)
        complete(b, 180)
        complete(one, 180)
        evidence['gates']['P2'] = {'status': 'PASS', 'hangs': [ah,bh], 'children_after': children(),
                                  'recovered_intents': [snapshot(i) for i in [one,a,b]], 'parent_unchanged': parent.pid}
        assert all(state(i)['claim_epoch']==2 for i in [one,a,b])
        print('P2 PASS: natural lease/durable60s retry recovery', flush=True)
        after = fixture('healthy_after')
        assert dispatch(after)
        complete(after)
        poison_t = fixture('poison_transcript')
        poison_p = fixture('poison_preparation', 'learning_preparation')
        assert dispatch(poison_t) and dispatch(poison_p)
        wait(lambda: state(poison_t)['state']=='failed' and state(poison_p)['state']=='failed', 700)
        assert state(poison_t)['claim_epoch']==4 and state(poison_p)['claim_epoch']==3
        before = [snapshot(i) for i in [poison_t,poison_p]]
        time.sleep(6)  # Several actual Beat cycles after exhaustion, no DB time rewrite.
        assert before == [snapshot(i) for i in [poison_t,poison_p]]
        final = fixture('healthy_final')
        assert dispatch(final)
        complete(final)
        assert parent.poll() is None
        evidence['gates']['repeated_hang'] = {'status': 'PASS', 'terminal': before, 'no_resurrection': True}
        evidence['gates']['healthy_after_kills'] = {'status': 'PASS', 'intent': snapshot(final)}
        print('Repeated-hang4/3 PASS; healthy-after-kills PASS', flush=True)
        # M2 phase C: the region-preparation stage (3 claims, its own region row).
        r_ok = region_fixture('region_healthy')
        assert dispatch(r_ok)
        complete(r_ok)
        assert region_row(r_ok)['status'] == 'ready' and state(r_ok)['claim_epoch'] == 1
        r_hang = region_fixture('hang_region')
        assert dispatch(r_hang)
        rh = hung(r_hang)
        wait(lambda: not alive(rh['pid']), 30)
        complete(r_hang, 240)
        assert state(r_hang)['claim_epoch'] == 2 and region_row(r_hang)['status'] == 'ready'
        r_poison = region_fixture('poison_region')
        assert dispatch(r_poison)
        wait(lambda: state(r_poison)['state'] == 'failed', 700)
        poisoned = region_row(r_poison)
        assert state(r_poison)['claim_epoch'] == 3 and poisoned['status'] == 'failed'
        assert poisoned['failure_code'] == 'preparation_failed' and poisoned['retryable'] is True
        before_region = snapshot(r_poison)
        time.sleep(6)  # Several actual Beat cycles after exhaustion, no DB time rewrite.
        assert before_region == snapshot(r_poison)
        r_after = region_fixture('region_after')
        assert dispatch(r_after)
        complete(r_after)
        assert parent.poll() is None
        evidence['gates']['region'] = {'status': 'PASS', 'healthy': snapshot(r_ok), 'hang_recovered': snapshot(r_hang),
                                       'hang': rh, 'poison_terminal': before_region, 'poison_region': poisoned,
                                       'no_resurrection': True, 'healthy_after': snapshot(r_after)}
        print('Region healthy/hang-recover/poison3/healthy-after PASS', flush=True)
        evidence['events'] = events()
        evidence['verdict'] = 'LOCAL M2-C PASS (isolated WSL; not a development-environment qualification)'
    except Exception as exc:
        evidence['verdict'] = 'BLOCKED'
        evidence['failure'] = type(exc).__name__ + ': ' + str(exc)
        evidence['events'] = events()
        raise
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(20)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(10)
        server.shutdown()
        server.server_close()
        from app.platform.supabase import close_process_clients
        close_process_clients()
        for handle in handles:
            handle.close()
        evidence['cleanup'] = {'own_processes_exited': all(p.poll() is not None for p in processes),
                               'no_hosted_access': True, 'isolated_redis_process_stopped': True,
                               'children_remaining': [pid for pid in children() if alive(pid)]}
        evidence['final_intents'] = pg.data("select coalesce(jsonb_agg(to_jsonb(i)-'claim_token'),'[]'::jsonb) from v3.video_work_intents i;")
        output.write_text(json.dumps(evidence, indent=2))


def _ping(client):
    try:
        return client.ping()
    except Exception:
        return False


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--local-only', action='store_true')
    parser.add_argument('--mode', choices=['worker', 'beat'])
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--pg-runtime')
    parser.add_argument('--redis-binary')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.mode:
        actor(args.mode, args.manifest)
    else:
        if not args.local_only:
            parser.error('--local-only required; hosted execution prohibited')
        proof(args.pg_runtime, args.redis_binary, args.output)
