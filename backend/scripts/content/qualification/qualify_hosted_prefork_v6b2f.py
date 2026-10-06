"""Owner-authorized B2-05 proof: hosted development, Linux prefork, no DDL.

Real V3 factories/repositories/RPCs; only manifest source/provider work is
deterministic. Short deadlines and Beat cadence are proof-process-only.
Stops at the first failed gate. Historical thread/local evidence is not reused.
"""
import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
from uuid import UUID, uuid4

from scripts.content.qualification.qualify_content_pool_v6b2f import guard as development_guard
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, launch_service

ROOT = Path(__file__).resolve().parents[3]
ROUND = '6B-2F-HOSTED-PREFORK'


def guard(authorized, config=None):
    development_guard(authorized)
    assert sys.platform == 'linux', 'Linux prefork required'
    if config is not None:
        assert config['round'] == ROUND
        assert config['project_ref'] == 'sqlcckgdfxyrepqawahn'


def source_hash():
    digest = hashlib.sha256()
    for path in sorted((ROOT / 'app').rglob('*.py')) + [Path(__file__).resolve(),
            ROOT / 'scripts/content/qualification/smoke_content_retry_v6b2e.py', ROOT / 'scripts/content/run_content_worker.py',
            ROOT / 'scripts/content/qualification/qualification_runtime_v6b2fc3.py']:
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def limits():
    from app.modules.content.worker import tasks as worker
    for task in (worker.process_prepared_video_v3, worker.prepare_video_learning_content):
        task.soft_time_limit, task.time_limit = 5, 10


def actor(mode, manifest):
    config = json.loads(manifest.read_text())
    guard(True, config)
    assert source_hash() == config['source_sha256'], 'Source drift'
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    base.RUN, base.DIRECTORY, base.ROLE = config, manifest.parent, mode
    durable=Run(manifest.parent)
    old_event=base.event
    def journal_event(kind, **data):
        old_event(kind,**data)
        durable.event(kind,component=mode,scenario_id=data.get('case','runtime'),
            intent_uuid=data.get('intent_id'),generation=data.get('generation'),claim_epoch=data.get('epoch'),
            status='OBSERVED',observations={k:data[k] for k in ['stage','task_id','task','parent','token_fingerprint'] if k in data})
        if kind=='child_started':
            from scripts.content.qualification.qualification_runtime_v6b2fc3 import identity
            durable.own('process',os.getpid(),component='worker-child',identity=identity(os.getpid()))
    base.event=journal_event
    from app.bootstrap.worker import celery_app
    from app.platform import supabase as database
    from celery.signals import after_task_publish, worker_process_init
    base.event('actor_started', mode=mode, source_sha256=source_hash(),
               production_limits=[celery_app.conf.task_soft_time_limit, celery_app.conf.task_time_limit])
    if mode == 'api':
        import uvicorn
        from app.main import app
        uvicorn.run(app, host='127.0.0.1', port=config['api_port'], log_level='warning')
        return
    if mode == 'beat':
        @after_task_publish.connect(weak=False)
        def published(headers=None, **kwargs):
            base.event('beat_published', task=headers['task'], task_id=headers['id'])
        celery_app.conf.beat_schedule['reconcile-content-work-intents']['schedule'] = 2.0
        celery_app.Beat(loglevel='WARNING', schedule=str(manifest.parent / 'beat')).run()
        return
    base.install()
    from app.modules.content.worker import tasks as worker
    # The old Windows smoke supplies a thread-local SDK. Explicitly remove that
    # fixture patch: qualify the CURRENT production PID-owned stable proxy.
    worker.supabase_service = database.supabase_service
    create = database.create_client
    def create_owned(*args, **kwargs):
        client = create(*args, **kwargs)
        base.event('client_created', owner_pid=os.getpid())
        return client
    database.create_client = create_owned
    @worker_process_init.connect(weak=False)
    def child(**kwargs):
        base.event('child_started', parent=os.getppid())
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    old_claim = VideoWorkIntentRepository.claim
    def claim(repo, identity, **kwargs):
        owner = old_claim(repo, identity, **kwargs)
        if owner:
            # Private ownership journal enables actual stale-write probes. Never
            # copied to public evidence; exact token fingerprints only there.
            raw = {'intent_id': str(owner.intent_id), 'video_id': str(owner.video_id),
                   'stage': owner.stage, 'generation': owner.generation,
                   'token': str(owner.token), 'epoch': owner.epoch,
                   'lease_expires_at': owner.lease_expires_at.isoformat()}
            target = manifest.parent / f'claim-{identity}-{owner.epoch}.json'
            target.write_text(json.dumps(raw)); target.chmod(0o600)
            durable.event('claim_lease',component='worker',intent_uuid=str(owner.intent_id),
                generation=owner.generation,claim_epoch=owner.epoch,
                observations={'stage':owner.stage,'lease_expires_at':owner.lease_expires_at.isoformat(),
                              'owner_pid':os.getpid()})
        return owner
    VideoWorkIntentRepository.claim = claim
    ingestion, preparation = worker.build_content_ingestion_service, worker.build_learning_content_preparation_service
    def hang(owner):
        case = base.case_for(owner.video_id)
        stage = 'learning_preparation' if 'prep' in case else 'transcript'
        if owner.stage == stage and (case.startswith('poison') or
                (case.startswith('hang') and owner.epoch == 1)):
            signal.signal(signal.SIGUSR1, signal.SIG_IGN)
            base.event('hang', case=case, intent_id=str(owner.intent_id), stage=owner.stage,
                       epoch=owner.epoch, generation=owner.generation)
            threading.Event().wait()
    def build_ingestion(client, *, claim):
        service = ingestion(client, claim=claim)
        delegate = service.transcript_provider
        class Source:
            def get_original_transcript(self, *args, **kwargs):
                hang(claim)
                return delegate.get_original_transcript(*args, **kwargs)
        service.transcript_provider = Source()
        return service
    def build_preparation(client, *, claim):
        service = preparation(client, claim=claim)
        delegate = service.resolution.extraction.extraction.provider
        class Provider:
            provider_name, model_name = delegate.provider_name, delegate.model_name
            def generate_structured(self, *args, **kwargs):
                hang(claim)
                return delegate.generate_structured(*args, **kwargs)
        service.resolution.extraction.extraction.provider = Provider()
        return service
    worker.build_content_ingestion_service, worker.build_learning_content_preparation_service = build_ingestion, build_preparation
    limits()
    from scripts.content.run_content_worker import main
    main()  # canonical launcher, not a parallel topology


def proof(output, *, remaining_only=False):
    if remaining_only:
        preflight=json.loads((ROOT/'docs/architecture/backend/remaining-b205-preflight.json').read_text())
        assert preflight['safe_empty_preflight'] and preflight['project_ref']=='sqlcckgdfxyrepqawahn'
        assert preflight['production_latest_mtime_utc'] < '2026-10-01T13:29:37+00:00', 'Production modification after retained hosted run'
        for name, recorded in preflight['production_files'].items():
            assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==recorded['sha256'], 'Production drift after preflight'
    import httpx
    from redis import Redis
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.worker.dispatch import ContentWorkDispatcher
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    from app.modules.content.domain.work_claims import ContentClaim, StaleContentClaim
    durable=Run(Path(os.environ['B205_DURABLE_RUN'])) if os.environ.get('B205_DURABLE_RUN') else Run.create(scope='authorized-development')
    assert durable.manifest['scope']=='authorized-development'
    directory=durable.directory
    nonce = secrets.token_hex(8)
    config = {'round': ROUND, 'project_ref': 'sqlcckgdfxyrepqawahn', 'nonce': nonce,
              'source_sha256': source_hash(), 'api_port': 18327,
              'word': 'preforktoken' + ''.join(chr(97 + int(c, 16)) for c in nonce),
              'remaining_only': remaining_only,
              'videos': {case: {'id': str(uuid4()), 'external_id': 'f'+secrets.token_hex(5)}
                         for case in (['poison_transcript','poison_prep','healthy_final'] if remaining_only else
                                      ['smoke_a','smoke_b','hang_p1','healthy_p1','hang_p2',
                                       'hang_prep_p2','due','poison_transcript','poison_prep','healthy_final'])}}
    manifest = directory / 'fixture.json'; manifest.write_text(json.dumps(config))
    durable.own('file',str(manifest))
    for fixture in config['videos'].values():durable.own('video',fixture['id'])
    evidence = {'round': ROUND, 'project_ref': config['project_ref'], 'nonce': nonce,
                'source_sha256': config['source_sha256'], 'runtime_directory': str(directory),
                'gates': {}, 'snapshots': {}, 'verdict': 'BLOCKED', 'processes': []}
    processes, streams = {}, []
    user = token = None
    email = f'deeplingo.v6b2f.{nonce}@example.invalid'
    broker = Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2, retry_on_timeout=False)
    repo = VideoWorkIntentRepository(db)
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    base.RUN, base.DIRECTORY, base.ROLE = config, directory, 'controller'
    def rows(name, **filters):
        query = db.schema('v3').table(name).select('*')
        for key, value in filters.items(): query = query.eq(key, str(value))
        return query.execute().data or []
    def fingerprints():
        result = {}
        for name in ['videos','video_transcripts','transcript_segments','concepts','learning_objects','session_activities']:
            values = sorted(rows(name), key=lambda row: row['id'])
            result[name] = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        return result
    def events(): return base.events()
    def checkpoint():
        evidence['events'] = events()
        output.write_text(json.dumps(evidence, indent=2))
        durable.event('evidence_checkpoint',component='controller',observations={'gates':evidence['gates']})
    def state(case): return base.snapshot(case)
    observed_replacements=set()
    def wait(predicate, label, timeout=180):
        deadline = time.monotonic() + timeout
        observed=0
        while time.monotonic() < deadline:
            for hung in [e for e in events() if e['kind']=='hang']:
                key=(hung['intent_id'],hung['epoch'])
                if key not in observed_replacements and replaced(hung):
                    observed_replacements.add(key)
                    durable.event('child_termination_replacement',component='controller',
                        scenario_id=hung['case'],intent_uuid=hung['intent_id'],claim_epoch=hung['epoch'],
                        generation=hung['generation'],observations={'terminated_pid':hung['pid'],
                        'replacement_children':[e['pid'] for e in events() if e['kind']=='child_started' and e['at']>hung['at']],
                        'snapshot':state(hung['case'])})
            value = predicate()
            if value: return value
            if processes.get('worker') and processes['worker'].poll() is not None:
                raise RuntimeError('Worker parent exited: '+label)
            if processes.get('beat') and processes['beat'].poll() is not None:
                raise RuntimeError('Beat exited: '+label)
            if time.monotonic()-observed>15:
                observed=time.monotonic()
                durable.event('health_snapshot',component='sentinel',observations={
                    'waiting_for':label,'redis_reachable':broker.ping(),'queued':broker.llen('celery'),
                    'unacked':broker.hlen('unacked'),'intents':[base.redacted_intent(r) for r in rows('video_work_intents')],
                    'stats':inspect().stats()})
            time.sleep(.3)
        raise RuntimeError('Gate deadline: '+label)
    def inspect():
        return celery_app.control.inspect(timeout=2)
    def start(mode):
        env = {**os.environ, 'CONTENT_WORK_SHORT_LEASE_PROOF':'true','CONTENT_WORK_LEASE_SECONDS':'15'}
        # Proof process environment only. No production defaults are edited.
        os.environ.update({key:env[key] for key in ['CONTENT_WORK_SHORT_LEASE_PROOF','CONTENT_WORK_LEASE_SECONDS']})
        process = launch_service(durable,'fastapi' if mode=='api' else mode,
            [sys.executable,'-m','scripts.content.qualification.qualify_hosted_prefork_v6b2f',mode,
             '--authorized-development','--config',str(manifest)])
        processes[mode] = process
        evidence['processes'].append({'mode':mode,'pid':process.pid})
    def admitted(case, publish=True):
        identity = repo.admit(user_id=UUID(user), video_id=UUID(config['videos'][case]['id']), action='import').intent_id
        if identity:durable.own('intent',str(identity))
        evidence['snapshots'][case+'_admitted'] = state(case); checkpoint()
        if publish: ContentWorkDispatcher(repo).dispatch(identity)
        return identity
    def hangs(case): return [e for e in events() if e['kind']=='hang' and e['case']==case]
    def replaced(hung):
        identity = hung['pid']
        return (not Path(f'/proc/{identity}').exists() and
            any(e['kind']=='child_started' and e['at']>hung['at'] and e['parent']==processes['worker'].pid for e in events()))
    def complete(case):
        snap = state(case)
        return snap if snap['learning_status']=='ready' else None
    before = None
    try:
        assert broker.ping()
        assert broker.llen('celery') == broker.hlen('unacked') == broker.zcard('unacked_index') == 0
        assert not rows('video_work_intents'), 'Existing intents: stop'
        assert not [row for row in rows('videos') if str(row.get('metadata',{}).get('fixture_round','')).startswith('6B-2')]
        control = inspect()
        evidence['preflight_workers'] = {'ping':control.ping(),'active':control.active(),
                                        'reserved':control.reserved(),'scheduled':control.scheduled()}
        assert not any(evidence['preflight_workers'].values()), 'Mixed existing worker: stop'
        before = fingerprints(); evidence['fingerprints_before'] = before; checkpoint()
        limits()  # producer headers, downstream dispatch and worker all agree
        start('worker'); start('api')
        stats = wait(lambda: inspect().stats(), 'worker startup', 45)
        assert len(stats)==1
        actual = next(iter(stats.values()))
        assert actual['pid']==processes['worker'].pid
        assert 'prefork' in actual['pool']['implementation'].lower()
        assert actual['pool']['max-concurrency']==2 and actual['prefetch_count']==2
        assert len(actual['pool']['processes'])==2
        queues = inspect().active_queues()
        assert [q['name'] for q in next(iter(queues.values()))]==['celery']
        evidence['topology'] = {'parent':actual['pid'],'children':actual['pool']['processes'],
                                'pool':actual['pool']['implementation'],'concurrency':2,
                                'prefetch_multiplier':1,'prefetch_count':2,'queue':'celery'}
        def health():
            try: return httpx.get('http://127.0.0.1:18327/health',timeout=2).status_code==200
            except httpx.HTTPError: return False
        wait(health,'API health',30)
        password = secrets.token_hex(24)
        user = str(db.auth.admin.create_user({'email':email,'password':password,'email_confirm':True}).user.id)
        durable.own('auth_user',user)
        config['user_id']=user; manifest.write_text(json.dumps(config)); checkpoint()
        signed = httpx.post(settings.SUPABASE_URL+'/auth/v1/token?grant_type=password',
            headers={'apikey':settings.SUPABASE_KEY},json={'email':email,'password':password},timeout=30)
        assert signed.status_code==200; token=signed.json()['access_token']
        initialized = httpx.post('http://127.0.0.1:18327/api/v1/v3/learner/me/initialize',
            headers={'Authorization':'Bearer '+token},json={'language_codes':['en'],'create_profile':True},timeout=30)
        assert initialized.status_code==200
        for case, fixture in config['videos'].items():
            db.schema('v3').table('videos').insert({'id':fixture['id'],'source':'youtube',
                'external_video_id':fixture['external_id'],'original_language_code':'en',
                'title':'Disposable hosted prefork '+case,'metadata':{'fixture_run':nonce,'fixture_round':ROUND}}).execute()
        if not remaining_only:
            admitted('smoke_a'); admitted('smoke_b')
            wait(lambda: complete('smoke_a') and complete('smoke_b'),'fork safety ordinary V3 smoke')
            evidence['gates']['P0']='PASS'; checkpoint()
            admitted('hang_p1'); h1=wait(lambda: hangs('hang_p1'),'P1 hung')[0]
            admitted('healthy_p1')
            wait(lambda: complete('healthy_p1'),'P1 healthy other slot')
            wait(lambda: replaced(h1),'P1 actual replacement',30)
            start('beat')
            wait(lambda: complete('hang_p1'),'P1 real lease/backoff recovery',240)
            evidence['gates']['P1']='PASS'; evidence['snapshots']['p1_recovered']=state('hang_p1'); checkpoint()
            # Preparation hangs after transcript succeeds, then occupy the other slot
            # with transcript hang; require actual reserved reconciler receipt.
            admitted('hang_prep_p2'); hp=wait(lambda: hangs('hang_prep_p2'),'P2 preparation hang')[0]
            admitted('hang_p2'); ht=wait(lambda: hangs('hang_p2'),'P2 transcript hang')[0]
            assert hp['pid']!=ht['pid'] and Path(f'/proc/{hp["pid"]}').exists() and Path(f'/proc/{ht["pid"]}').exists()
            admitted('due',publish=False)
            def reserved_reconciler():
                value=inspect().reserved() or {}
                selected=[r for group in value.values() for r in group if r['name']=='deeplingo.reconcile_content_work_intents']
                return selected
            reserved=wait(reserved_reconciler,'exact all-slot starvation reserved reconciler',8)
            evidence['starvation_reserved']=reserved; checkpoint()
            wait(lambda: replaced(hp) and replaced(ht),'P2 both replaced',30)
            receipts={r['id'] for r in reserved}
            wait(lambda:any(e['kind']=='task_finished' and e.get('task_id') in receipts for e in events()),'starved reconciler executes',30)
            wait(lambda:complete('hang_prep_p2') and complete('hang_p2') and complete('due'),'P2 automatic recovery',240)
            for case, hung in [('hang_p1',h1),('hang_prep_p2',hp),('hang_p2',ht)]:
                snap=state(case); intent=next(r for r in snap['intents'] if r['id']==hung['intent_id'])
                assert intent['claim_epoch']==2 and intent['generation']==1 and intent['state']=='completed'
                private=json.loads((directory/f'claim-{intent["id"]}-1.json').read_text())
                old=ContentClaim(UUID(private['intent_id']),UUID(private['video_id']),private['stage'],private['generation'],
                    UUID(private['token']),private['epoch'],datetime.fromisoformat(private['lease_expires_at']))
                for attack in ['success','failure']:
                    try:
                        if attack=='failure': repo.record_failure(old,failure_code='unknown_failure',failure_class='unknown',explicit_retry=True)
                        elif old.stage=='transcript': repo.complete_transcript(old)
                        else: repo.finish_preparation(old,status='ready',usable_count=1,support_language_code='vi',failure_code=None)
                        raise AssertionError('Stale owner committed')
                    except StaleContentClaim: pass
                assert state(case)['intents']==snap['intents']
                evidence['snapshots'][case+'_recovered_fenced']=snap
            evidence['gates']['P2']='PASS'; evidence['gates']['both_stages_fencing']='PASS'; checkpoint()
        else:
            retained=json.loads((ROOT/'docs/architecture/backend/prior-evidence-validity-v6b2fc3.json').read_text())
            assert all(v=='VALID' for v in retained['retained'].values())
            evidence['retained_prior']=retained
            durable.checkpoint('remaining-only','PRECONDITION_VERIFIED',observations={'topology':evidence['topology']})
            start('beat')
        durable.checkpoint('repeated-hangs','FAULT_ARMED')
        admitted('poison_transcript'); admitted('poison_prep')
        def exhausted():
            return all(any(r['stage']==stage and r['state']=='failed' and r['claim_epoch']==budget for r in state(case)['intents'])
                for case,stage,budget in [('poison_transcript','transcript',4),('poison_prep','learning_preparation',3)])
        wait(exhausted,'repeated hangs finite terminal',720)
        terminal={case:state(case) for case in ['poison_transcript','poison_prep']}
        for case, budget in [('poison_transcript',4),('poison_prep',3)]:
            found=hangs(case); assert len(found)==budget and all(replaced(e) for e in found)
        for case,stage,budget in [('poison_transcript','transcript',4),('poison_prep','learning_preparation',3)]:
            claims=[e for e in events() if e['kind']=='claim' and e['case']==case and e['stage']==stage]
            assert len(claims)==budget and [e['epoch'] for e in claims]==list(range(1,budget+1))
            assert len({e['intent_id'] for e in claims})==len({e['generation'] for e in claims})==1
            assert len({e['token_fingerprint'] for e in claims})==budget
            evidence['snapshots'][case+'_claims']=claims
            durable.checkpoint(case,'TERMINAL_VERIFIED',observations={'claims':claims,'snapshot':terminal[case]})
        terminal_events=events()
        execution_before={case:len([e for e in terminal_events if e['kind'] in {'claim','hang','external_started','published'} and e.get('case')==case]) for case in terminal}
        task_ids={e['task_id'] for e in terminal_events if e['kind']=='published' and e.get('case') in terminal}
        task_starts_before=len([e for e in terminal_events if e['kind']=='task_started' and e.get('task_id') in task_ids])
        for cycle in [1,2]:
            receipts={e.get('task_id') for e in events() if e['kind']=='beat_published'}
            wait(lambda:any(e['kind']=='task_finished' and e.get('task_id') not in receipts and
                e.get('task')=='deeplingo.reconcile_content_work_intents' for e in events()),
                'additional completed reconciliation cycle '+str(cycle),30)
            assert all(state(case)['intents']==terminal[case]['intents'] for case in terminal)
            assert all(len([e for e in events() if e['kind'] in {'claim','hang','external_started','published'} and e.get('case')==case])==execution_before[case] for case in terminal)
            assert len([e for e in events() if e['kind']=='task_started' and e.get('task_id') in task_ids])==task_starts_before
            durable.checkpoint('no-resurrection-'+str(cycle),'RECOVERY_VERIFIED',observations={'terminal':terminal})
        evidence['gates']['transcript_claim4']='PASS'
        evidence['gates']['preparation_claim3']='PASS'
        evidence['gates']['two_completed_cycles_no_resurrection']='PASS'
        admitted('healthy_final'); wait(lambda:complete('healthy_final'),'healthy after replacement')
        evidence['gates']['repeated_hangs_budgets_no_resurrection']='PASS'
        evidence['gates']['healthy_after_kills']='PASS'
        evidence['snapshots']['terminal']=terminal
        durable.checkpoint('healthy-after-kills','TERMINAL_VERIFIED',observations={'snapshot':state('healthy_final'),'parent':processes['worker'].pid,'stats':inspect().stats()})
        clients={e['pid'] for e in events() if e['kind']=='client_created'}
        assert all(e['pid'] in clients for e in events() if e['kind']=='claim')
        worker_log='\n'.join(p.read_text(errors='replace') for p in directory.glob('worker-*.stderr.log'))
        assert not any(s in worker_log.lower() for s in ['event loop is closed','different loop','closed client','connection pool is closed'])
        evidence['gates']['resource_lifecycle']='PASS'
        evidence['verdict']='PHASE 1 LIVE PASS — CLEANUP/REGRESSION PENDING'; checkpoint()
    except Exception as exc:
        import traceback
        evidence['failure_type']=type(exc).__name__
        evidence['failure_message']=str(exc) if isinstance(exc, (AssertionError, RuntimeError)) else 'Redacted external error'
        evidence['failure_frames']=[{'function':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__)]
        checkpoint()
        raise
    finally:
        for mode in ['beat','api','worker']:
            process=processes.get(mode)
            if process and process.poll() is None:
                process.terminate()
                try: process.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    # Exclusively owned parent/recorded descendants; no name kill.
                    owned={e['pid'] for e in events() if e['kind']=='child_started' and e['parent']==process.pid}
                    for pid in owned:
                        status=Path(f'/proc/{pid}/status')
                        if status.exists() and f'PPid:\t{process.pid}\n' in status.read_text(): os.kill(pid,signal.SIGKILL)
                    process.kill(); process.wait(timeout=10)
        evidence['audit_before_cleanup']={case:state(case) for case,f in config['videos'].items() if rows('videos',id=f['id'])}
        concepts=set()
        for fixture in config['videos'].values():
            existing=rows('videos',id=fixture['id'])
            if not existing: continue
            assert existing[0]['metadata'].get('fixture_run')==nonce
            assert all(r['user_id']==user for r in rows('learner_videos',video_id=fixture['id']))
            concepts.update(r['concept_id'] for r in rows('learning_objects',video_id=fixture['id']))
            db.schema('v3').table('learning_objects').delete().eq('video_id',fixture['id']).execute()
            db.schema('v3').table('videos').delete().eq('id',fixture['id']).execute()
        for identity in concepts:
            assert not rows('learning_objects',concept_id=identity)
            assert rows('concepts',id=identity)[0]['normalized_text']==config['word']
            db.schema('v3').table('concepts').delete().eq('id',identity).execute()
        if token:
            response=httpx.post(settings.SUPABASE_URL+'/auth/v1/logout?scope=global',
                headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+token},timeout=30)
            assert response.status_code in {200,204}
        if user:
            assert db.auth.admin.get_user_by_id(user).user.email==email
            db.auth.admin.delete_user(user)
        owned={e['task_id'] for e in events() if e['kind'] in {'published','beat_published','task_started'} and e.get('task_id')}
        removed=[]
        for key in broker.scan_iter():
            if broker.type(key)==b'list':
                assert broker.llen(key)<=1000
                for raw in broker.lrange(key,0,999):
                    identity=message(raw)['id']
                    if identity in owned: removed.append({'id':identity,'count':broker.lrem(key,1,raw)})
        for tag,raw in broker.hgetall('unacked').items():
            envelope,_,_=json.loads(raw)
            if envelope.get('headers',{}).get('id') in owned:
                assert broker.hget('unacked',tag)==raw
                broker.hdel('unacked',tag); broker.zrem('unacked_index',tag)
                removed.append({'id':envelope['headers']['id'],'unacked':True})
        assert not any(rows('videos',id=f['id']) or rows('video_work_intents',video_id=f['id']) for f in config['videos'].values())
        after=fingerprints()
        assert before is None or after==before, 'Shared fingerprint changed'
        assert not any(u.email==email for u in db.auth.admin.list_users())
        evidence['cleanup']={'db_residue':0,'auth_residue':0,'removed_receipts':removed,
            'queued':broker.llen('celery'),'unacked':broker.hlen('unacked'),'unacked_index':broker.zcard('unacked_index'),
            'fingerprints_after':after,'shared_unchanged':before==after,'owned_processes_stopped':True,'no_purge':True}
        checkpoint()
        durable.checkpoint('cleanup','CLEANED',observations=evidence['cleanup'])
        for stream in streams: stream.close()
        broker.close()
        print(json.dumps({'verdict':evidence['verdict'],'gates':evidence['gates'],'cleanup':evidence['cleanup'],
                          'evidence':str(output)}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['proof','worker','beat','api'])
    parser.add_argument('--authorized-development',action='store_true')
    parser.add_argument('--config',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'docs/architecture/backend/prefork-hosted-live-v6b2f.json')
    parser.add_argument('--remaining-only',action='store_true',help='Only authorized incomplete B2-05 gates; never Phase2')
    parser.add_argument('--inspect-resume',type=Path,help='Read-only reconcile of durable run; does NOT execute scenarios')
    args=parser.parse_args(); guard(args.authorized_development)
    if args.inspect_resume:
        from scripts.content.qualification.qualification_runtime_v6b2fc3 import (
            reconcile,
            same_process,
        )
        from app.platform.supabase import supabase_service as db
        from redis import Redis
        from app.platform.config import settings
        run=Run(args.inspect_resume)
        if run.manifest['scope']!='authorized-development':raise RuntimeError('Wrong run scope')
        intents=[]
        for owned in run.resources('intent'):
            intents.extend(db.schema('v3').table('video_work_intents').select('id,state,generation,claim_epoch').eq('id',owned['resource_id']).execute().data or [])
        broker=Redis.from_url(settings.REDIS_URL,socket_timeout=2,socket_connect_timeout=2)
        try:reachable=broker.ping()
        finally:broker.close()
        processes=[e for e in run.resources('process') if e['component'] in {'worker','beat','fastapi'}]
        observations={'reachable':bool(reachable),'pending':any(i['state'] in {'pending','dispatched','running'} for i in intents),
            'terminal':bool(intents) and all(i['state'] in {'completed','failed'} for i in intents),
            'business_verified':False,'owned_services_alive':len(processes)==3 and all(same_process(e['identity']) for e in processes),
            'manifest_intents_found':len(intents)}
        print(json.dumps({'decision':reconcile(run,observations),'observations':observations,'read_only':True}))
    elif args.mode=='proof': proof(args.output,remaining_only=args.remaining_only)
    else: actor(args.mode,args.config)


if __name__=='__main__': main()
