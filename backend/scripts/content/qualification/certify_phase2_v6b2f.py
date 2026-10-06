"""Authorized development Phase2 certification only; no production repair or DDL."""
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
import threading
import time
from uuid import UUID, uuid4
from scripts.content.qualification.qualification_runtime_v6b2fc3 import (
    Run,
    ROOT,
    launch_service,
    same_process,
    now,
    redact,
)
from scripts.content.qualification import qualify_hosted_prefork_v6b2f as hosted
from scripts.content.qualification.phase2_semantics_v6b2fh import (
    DueRetryFault,
    semantic_events,
    verify_failed_due,
    wait_for,
    publication_receipts,
)
from scripts.content.qualification.diagnostics_v6b2fh2 import log_tails

FOLDER=ROOT/'docs/architecture/backend'
MODULE='scripts.content.qualification.certify_phase2_v6b2f'
TARGETED_ARTIFACT='phase2-h2-resume-live-v6b2f.json'
CASES=['initial','network','ack','duplicate','queued','transient','prep_transient','broker','death','permanent','unknown','healthy']
TARGETED_CASES=['prep_transient','death','permanent','unknown','healthy','claim_death']


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def source_hash():
    return digest({'hosted':hosted.source_hash(),'phase2':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'semantic_helper':hashlib.sha256((ROOT/'scripts/content/qualification/phase2_semantics_v6b2fh.py').read_bytes()).hexdigest(),
        'bounded_diagnostics':hashlib.sha256((ROOT/'scripts/content/qualification/diagnostics_v6b2fh2.py').read_bytes()).hexdigest()})


def limits():
    from app.modules.content.worker import tasks as worker
    for task in [worker.process_prepared_video_v3,worker.prepare_video_learning_content]:
        task.soft_time_limit,task.time_limit=20,30


def actor(mode,directory):
    run=Run(directory); config=json.loads((directory/'fixture.json').read_text())
    hosted.guard(True,config)
    assert config['phase2_sha256']==source_hash()
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    from app.modules.content.worker import dispatch as dispatcher
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.platform.supabase import supabase_service as db
    from app.bootstrap.worker import celery_app
    from celery.signals import task_prerun
    inherited_event=base.event
    def fixture_event(kind,**data):
        if kind=='death_window':
            # Legacy smoke records only case/epoch here. Enrich before the C3
            # relay so replaced PIDs are never the logical synchronization key.
            row=db.schema('v3').table('video_work_intents').select('id,generation,stage,claim_epoch').eq(
                'video_id',config['videos']['death']['id']).eq('stage','transcript').execute().data[0]
            assert row['claim_epoch']==data['epoch']==2
            data.update(intent_id=row['id'],generation=row['generation'],stage=row['stage'])
        return inherited_event(kind,**data)
    base.event=fixture_event
    publish=dispatcher._publish
    def scoped_publish(intent):
        case=next(k for k,v in config['videos'].items() if v['id']==str(intent.video_id))
        if mode=='api' and case=='initial':
            base.event('initial_publish_failed',case=case,intent_id=str(intent.id))
            raise ConnectionError('Fixture-scoped post-admission loss')
        if mode=='api' and case=='network':
            # Exercise the actual production publisher with only its owned
            # connection construction redirected to a refused local socket.
            original=celery_app.connection_for_write
            started=time.monotonic()
            def refused(**kwargs):return celery_app.Connection('redis://127.0.0.1:1/0',**kwargs)
            celery_app.connection_for_write=refused
            try:return publish(intent)
            finally:
                celery_app.connection_for_write=original
                base.event('scoped_connect_failed',case=case,intent_id=str(intent.id),seconds=time.monotonic()-started)
        receipt=publish(intent)
        # API/Beat do not install base's worker publisher wrapper.
        if mode!='worker':base.event('published',case=case,stage=intent.stage,intent_id=str(intent.id),task_id=receipt)
        return receipt
    dispatcher._publish=scoped_publish
    ack=VideoWorkIntentRepository.record_dispatch
    def record(repo,intent_id,*,accepted):
        intent=repo.get(intent_id)
        case=next(k for k,v in config['videos'].items() if v['id']==str(intent.video_id))
        if mode=='api' and case=='ack' and accepted:
            base.event('producer_exit_after_publish',case=case,intent_id=str(intent_id))
            os._exit(86)
        return ack(repo,intent_id,accepted=accepted)
    VideoWorkIntentRepository.record_dispatch=record
    if mode=='worker':
        # Install AFTER the inherited smoke adapters. Only F11 bypasses their
        # older one-shot broker fault, so two independent adapters cannot mask
        # one another. All other fixture adapters remain unchanged.
        inherited_install=base.install
        def install_phase2():
            inherited_install()
            inherited_publish=dispatcher._publish
            old_claim=VideoWorkIntentRepository.claim
            def claim_boundary(repo,identity,**kwargs):
                owner=old_claim(repo,identity,**kwargs)
                target=config['videos'].get('claim_death',{}).get('id')
                if owner and str(owner.video_id)==target and owner.stage=='transcript' and owner.epoch==1:
                    signal.signal(signal.SIGUSR1,signal.SIG_IGN)
                    run.event('CLAIM_BOUNDARY_FAULT',component='worker',scenario_id='F03',
                        intent_uuid=str(owner.intent_id),generation=owner.generation,claim_epoch=owner.epoch,
                        observations={'stage':owner.stage,'before_factory':True})
                    # Pause AFTER actual DB claim, BEFORE returning to the task
                    # factory. Controller kills this exact registered child.
                    threading.Event().wait(60)
                    raise RuntimeError('F03 owned child was not killed before deadline')
                return owner
            VideoWorkIntentRepository.claim=claim_boundary
            def persisted(identity):
                row=db.schema('v3').table('video_work_intents').select('*').eq('id',str(identity)).execute().data[0]
                return row,datetime.now(UTC)  # same scanner clock, NOT DB clock
            def broker_publish(intent):
                receipt=publish(intent)
                base.event('published',case='broker',stage=intent.stage,intent_id=str(intent.id),task_id=receipt)
                return receipt
            broker_target=config['videos'].get('broker',{}).get('id')
            fault=DueRetryFault(run,video_id=broker_target,snapshot=persisted,
                publish=broker_publish,component='worker')
            def semantic_publish(intent):
                if str(intent.video_id)==broker_target and intent.stage=='transcript':return fault(intent)
                return inherited_publish(intent)
            dispatcher._publish=semantic_publish
        base.install=install_phase2
        @task_prerun.connect(weak=False)
        def hold_ack(task=None,args=None,**kwargs):
            if task.name!='deeplingo.process_prepared_video_v3':return
            intent=VideoWorkIntentRepository(db).get(UUID(args[0]))
            if str(intent.video_id)!=config['videos'].get('ack',{}).get('id'):return
            marker=directory/'ack-held'
            try:
                with marker.open('x'):pass
            except FileExistsError:return
            base.event('ack_delivery_held',case='ack',intent_id=str(intent.id))
            wait_for(run,lambda:(directory/'release-ack').exists(),'F08 controller releases owned delivery',
                diagnose=lambda:{'intent_uuid':str(intent.id),'release_exists':(directory/'release-ack').exists()},timeout=25,tick=.05)
    hosted.limits=limits
    hosted.actor(mode,directory/'fixture.json')


def proof(directory, *, targeted=False):
    hosted.guard(True)
    import celery
    assert __debug__ and celery.__version__=='5.4.0'
    run=Run(directory)
    assert run.manifest['scope']=='authorized-development'
    import httpx
    from redis import Redis
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.domain.work_claims import ContentClaim, StaleContentClaim
    from app.modules.content.worker.dispatch import _publish
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    nonce=secrets.token_hex(8)
    config={'round':hosted.ROUND,'phase':'6B-2F-PHASE2','project_ref':'sqlcckgdfxyrepqawahn',
        'nonce':nonce,'source_sha256':hosted.source_hash(),'phase2_sha256':source_hash(),'api_port':18329,
        'word':'combinedtoken'+''.join(chr(97+int(c,16)) for c in nonce),
        'targeted':targeted,
        'videos':{case:{'id':str(uuid4()),'external_id':'p'+secrets.token_hex(5)} for case in (TARGETED_CASES if targeted else CASES)}}
    manifest=directory/'fixture.json'; manifest.write_text(json.dumps(config));run.own('file',str(manifest))
    for v in config['videos'].values():run.own('video',v['id'])
    base.RUN,base.DIRECTORY,base.ROLE=config,directory,'controller'
    output=FOLDER/(TARGETED_ARTIFACT if targeted else 'phase2-live-v6b2f.json')
    evidence={'round':'6B-2F-PHASE2','run_id':run.manifest['run_id'],'nonce':nonce,'project_ref':config['project_ref'],
        'source_sha256':source_hash(),'runtime_directory':str(directory),'gates':{},'snapshots':{},'processes':[],
        'verdict':'RUNNING — NOT CERTIFIED','targeted':targeted}
    handles={};user=token=None; before=None
    email=f'deeplingo.phase2.{nonce}@example.invalid'
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    repo=VideoWorkIntentRepository(db)
    def rows(name,**filters):
        query=db.schema('v3').table(name).select('*')
        for key,value in filters.items():query=query.eq(key,str(value))
        return query.execute().data or []
    def fingerprint():return {name:digest(sorted(rows(name),key=lambda r:r['id'])) for name in
        ['videos','video_transcripts','transcript_segments','concepts','learning_objects','session_activities']}
    def events():return base.events()
    def checkpoint(label):
        evidence['events']=events();output.write_text(json.dumps(evidence,indent=2))
        run.event('evidence_checkpoint',component='controller',scenario_id=label,observations={'gates':evidence['gates']})
    def mark(ids,details):
        for scenario in ids.split(','):
            evidence['gates'][scenario]={'status':'PASS','details':details}
            run.checkpoint(scenario,'RECOVERY_VERIFIED',observations=details)
        checkpoint(ids)
    def state(case):return base.snapshot(case)
    def intent(case,stage='transcript'):
        values=rows('video_work_intents',video_id=config['videos'][case]['id'])
        return max((r for r in values if r['stage']==stage),key=lambda r:r['generation'],default=None)
    def wait(predicate,label,timeout=420):
        def diagnose():
            return {'redis':broker.ping(),'queued':broker.llen('celery'),'unacked':broker.hlen('unacked'),
                'owned_services':{k:h.poll() is None for k,h in handles.items()},
                'intents':[base.redacted_intent(r) for v in config['videos'].values()
                    for r in rows('video_work_intents',video_id=v['id'])],
                'last_semantic_events':run.recent_context(),
                'process_logs':log_tails(run),
                'fault_adapter_state':{'F11_release':any(e.get('event')=='FAULT_RELEASED' for e in run.events()),
                    'ack_release':(directory/'release-ack').exists()}}
        return wait_for(run,predicate,label,diagnose=diagnose,timeout=timeout)
    def stop(mode):
        h=handles.get(mode)
        if h and h.poll() is None:
            h.terminate()
            deadline=time.monotonic()+25
            while h.poll() is None and time.monotonic()<deadline:time.sleep(.1)
            if h.poll() is None:raise RuntimeError('Owned service stop deadline')
            h.wait(timeout=1)
        run.event('owned_service_stopped',component='controller',scenario_id='restart',observations={'mode':mode,'pid':h.pid if h else None})
    def start(mode):
        h=launch_service(run,'fastapi' if mode=='api' else mode,[sys.executable,'-m',MODULE,mode,'--authorized-development-phase2','--run',str(directory)])
        handles[mode]=h;evidence['processes'].append({'mode':mode,'pid':h.pid})
        if mode=='api':
            def healthy():
                try:return httpx.get('http://127.0.0.1:18329/health',timeout=2).status_code==200
                except httpx.HTTPError:return False
            wait(healthy,'API startup',45)
        elif mode=='worker':
            stats=wait(lambda:celery_app.control.inspect(timeout=2).stats(),'worker startup',45)
            assert len(stats)==1;actual=next(iter(stats.values()))
            assert actual['pid']==h.pid and 'prefork' in actual['pool']['implementation'].lower()
            assert actual['pool']['max-concurrency']==2 and actual['prefetch_count']==2
            queues=celery_app.control.inspect(timeout=2).active_queues()
            assert [q['name'] for q in next(iter(queues.values()))]==['celery']
            evidence['topology']={'linux':True,'parent':h.pid,'children':actual['pool']['processes'],
                'pool':actual['pool']['implementation'],'concurrency':2,'prefetch':1,'queue':'celery','beat_separate':True}
            checkpoint('topology')
    def api(case):
        started=time.monotonic()
        result=httpx.post('http://127.0.0.1:18329/api/v1/v3/learner/me/library/videos',
            headers={'Authorization':'Bearer '+token},json={'url':'https://www.youtube.com/watch?v='+config['videos'][case]['external_id']},timeout=40)
        assert result.status_code==202,(case,result.status_code)
        row=intent(case);run.own('intent',row['id']);run.checkpoint(case,'PRECONDITION_VERIFIED',observations=state(case))
        evidence['snapshots'][case+'_admitted']=state(case);checkpoint(case)
        return time.monotonic()-started
    def ready(case):
        snap=state(case)
        return snap if snap['learning_status']=='ready' and all(r['state']=='completed' for r in snap['intents']) else None
    def terminal(case):
        row=intent(case)
        return row if row and row['state']=='failed' else None
    def business(case):
        vid=config['videos'][case]['id'];tracks=rows('video_transcripts',video_id=vid)
        return {name:digest(value) for name,value in {'video':rows('videos',id=vid),'transcripts':tracks,
            'segments':[r for track in tracks for r in rows('transcript_segments',transcript_id=track['id'])],
            'objects':rows('learning_objects',video_id=vid),
            'intents':[base.redacted_intent(r) for r in rows('video_work_intents',video_id=vid)]}.items()}
    try:
        assert broker.ping() and broker.llen('celery')==broker.hlen('unacked')==broker.zcard('unacked_index')==0
        assert not rows('video_work_intents')
        probe=celery_app.control.inspect(timeout=2)
        assert not any([probe.ping(),probe.active(),probe.reserved(),probe.scheduled()])
        before=fingerprint();evidence['fingerprints_before']=before;checkpoint('preflight')
        os.environ.update(CONTENT_WORK_SHORT_LEASE_PROOF='true',CONTENT_WORK_LEASE_SECONDS='45')
        limits();start('api');start('worker');start('beat')
        password=secrets.token_hex(24)
        user=str(db.auth.admin.create_user({'email':email,'password':password,'email_confirm':True}).user.id)
        run.own('auth_user',user);config['user_id']=user;manifest.write_text(json.dumps(config))
        signed=httpx.post(settings.SUPABASE_URL+'/auth/v1/token?grant_type=password',headers={'apikey':settings.SUPABASE_KEY},json={'email':email,'password':password},timeout=30)
        assert signed.status_code==200;token=signed.json()['access_token']
        initialized=httpx.post('http://127.0.0.1:18329/api/v1/v3/learner/me/initialize',headers={'Authorization':'Bearer '+token},
            json={'language_codes':['en'],'create_profile':True},timeout=30)
        assert initialized.status_code==200
        for case,v in config['videos'].items():db.schema('v3').table('videos').insert({'id':v['id'],'source':'youtube',
            'external_video_id':v['external_id'],'original_language_code':'en','title':'Disposable Phase2 '+case,
            'metadata':{'fixture_run':nonce,'fixture_round':'6B-2F-PHASE2'}}).execute()
        if not targeted:
            # Group 1: pending state and all-service restart, then real scoped broker failure.
            stop('beat');stop('worker');api('initial');assert broker.llen('celery')==0 and intent('initial')['state']=='pending'
            evidence['snapshots']['pending_before_all_restart']=state('initial');checkpoint('S05 before stop')
            stop('api');start('api');start('worker');start('beat')
            wait(lambda:ready('initial'),'automatic pending recovery')
            mark('F01,S01,S05',{'same_intent':True,'no_manual_enqueue':True,'snapshot':state('initial')})
            seconds=api('network');assert seconds<40
            wait(lambda:ready('network'),'scoped broker recovery')
            faults=[e for e in events() if e['kind']=='scoped_connect_failed'];assert faults and faults[-1]['seconds']<10
            mark('F02',{'http_seconds':seconds,'publish_seconds':faults[-1]['seconds'],'actual_refused_kombu_connection':True})
            # Group 2: duplicate queued receipts and worker restart.
            stop('beat');stop('worker');api('queued');assert broker.llen('celery')>=1
            api('duplicate');dup=intent('duplicate')['id'];receipts=[_publish(repo.get(UUID(dup))) for _ in range(2)]
            run.event('duplicate_receipts',component='controller',scenario_id='F07',intent_uuid=dup,observations={'task_ids':receipts})
            assert len(set(receipts))==2
            start('worker');start('beat');wait(lambda:ready('queued') and ready('duplicate'),'queued restart and duplicate')
            assert intent('duplicate')['claim_epoch']==1 and len(rows('learning_objects',video_id=config['videos']['duplicate']['id']))==1
            mark('F07,S02',{'distinct_receipts':receipts,'canonical_transcript_epoch':1,'canonical_occurrences':1})
            # Group 3: real API exit AFTER Redis acceptance, before dispatch ACK.
            stop('beat');stop('worker');(directory/f'expected-exit-{handles["api"].pid}').touch()
            try:api('ack');raise AssertionError('Expected lost HTTP receipt')
            except httpx.TransportError:pass
            wait(lambda:handles['api'].poll() is not None,'F08 producer exit after receipt loss',20)
            handles['api'].wait(timeout=1);assert handles['api'].poll()==86
            ackrow=intent('ack');run.own('intent',ackrow['id']);assert ackrow['state']=='pending' and ackrow['last_dispatched_at'] is None
            assert broker.llen('celery')>=1
            evidence['snapshots']['ack_after_producer_exit']=state('ack');checkpoint('F08 receipt lost')
            start('api');start('worker');start('beat')
            wait(lambda:(directory/'ack-held').exists(),'original delivery held',15)
            wait(lambda:len(publication_receipts(events(),ackrow['id']))>=2,'automatic ACK republish',20)
            (directory/'release-ack').touch();wait(lambda:ready('ack'),'ACK duplicate reconciliation')
            assert intent('ack')['claim_epoch']==1 and len(rows('learning_objects',video_id=config['videos']['ack']['id']))==1
            mark('F08',{'producer_exit':86,'same_uuid':ackrow['id'],'published_receipts':len([e for e in events() if e['kind']=='published' and e.get('case')=='ack']),'canonical_claims':1})
            # Group 4: scheduled retry survives every owned service restart.
            api('transient')
            wait(lambda:(intent('transient') or {}).get('next_retry_at'),'future retry schedule')
            future=base.redacted_intent(intent('transient'));assert future['claim_epoch']==1
            assert datetime.fromisoformat(future['next_retry_at'])>datetime.now(UTC)
            evidence['snapshots']['retry_before_restart']=state('transient');checkpoint('retry restart')
            for mode in ['beat','worker','api']:stop(mode)
            for mode in ['api','worker','beat']:start(mode)
            wait(lambda:ready('transient'),'durable retry after restart')
            assert intent('transient')['claim_epoch']==2
            mark('F09,F10,S03',{'before':future,'after':state('transient'),'no_manual_enqueue':True})
        if not targeted:
            api('broker')
            scheduled=wait(lambda:(intent('broker') or {}).get('next_retry_at'),'F11 persisted future retry')
            original=base.redacted_intent(intent('broker'))
            assert original['claim_epoch']==1 and datetime.fromisoformat(scheduled)>datetime.now(UTC)
            control=DueRetryFault(run,video_id=config['videos']['broker']['id'],snapshot=None,publish=None,component='controller')
            control.arm(original)
            def failure_observed():
                current=base.redacted_intent(intent('broker'))
                if not semantic_events(run,current,'INTENT_PUBLICATION_FAILED'):return False
                verify_failed_due(run,original,current)
                return current
            wait(failure_observed,'F11 injected publication failure and persisted schedule')
            evidence['snapshots']['due_broker_loss']=state('broker');checkpoint('F11 due fault')
            control.release(original)
            wait(lambda:ready('broker'),'automatic retry publish after broker loss')
            assert intent('broker')['claim_epoch']==2
            assert semantic_events(run,original,'INTENT_PUBLICATION_SUCCEEDED')
            mark('F11',{'failed_send_consumed_no_claim':True,'same_generation':original['generation'],
                'same_uuid':original['id'],'completed_epoch':2,'publisher_component':'worker','no_manual_enqueue':True})
        # Group 5: terminal classes and concurrent healthy work.
        for case in ['permanent','unknown','prep_transient']:api(case)
        wait(lambda:(intent('prep_transient','learning_preparation') or {}).get('next_retry_at'),'F15 poison preparation scheduled')
        poison_before=base.redacted_intent(intent('prep_transient','learning_preparation'))
        api('healthy');wait(lambda:ready('healthy'),'F15 healthy progresses while poison retry pending')
        poison_during=base.redacted_intent(intent('prep_transient','learning_preparation'))
        assert poison_during['state']=='pending' and poison_during['claim_epoch']==1
        evidence['snapshots']['F15_healthy_while_poison_pending']={'poison':poison_during,'healthy':state('healthy')}
        wait(lambda:terminal('permanent') and terminal('unknown') and ready('healthy') and ready('prep_transient'),'terminal class and healthy fixtures')
        for case,kind in [('permanent','permanent'),('unknown','unknown')]:
            row=intent(case);assert row['claim_epoch']==1 and row['failure_class']==kind
            evidence['snapshots'][case+'_terminal']=state(case)
        old_cycles=len([e for e in events() if e['kind']=='task_finished' and e.get('task')=='deeplingo.reconcile_content_work_intents'])
        wait(lambda:len([e for e in events() if e['kind']=='task_finished' and e.get('task')=='deeplingo.reconcile_content_work_intents'])>=old_cycles+2,'terminal exclusion cycles')
        assert all(state(case)['intents']==evidence['snapshots'][case+'_terminal']['intents'] for case in ['permanent','unknown'])
        assert state('permanent')['processing_status']==state('unknown')['processing_status']=='failed'
        mark('F13,F14,F15',{'permanent_epoch':1,'unknown_epoch':1,'two_extra_cycles':True,'healthy':state('healthy')})
        # Separate F03: block immediately AFTER the durable claim and BEFORE
        # any ingestion factory/external work, then kill only the owned child.
        if targeted:
            api('claim_death')
            def claim_boundary_window():
                row=intent('claim_death')
                if not row or row['state']!='running' or row['claim_epoch']!=1:return None
                return next((e for e in run.events() if e.get('event')=='CLAIM_BOUNDARY_FAULT'
                    and e.get('intent_uuid')==row['id'] and e.get('claim_epoch')==1),None)
            boundary=wait(claim_boundary_window,'F03 persisted epoch1 claim before factory')
            f03_before=state('claim_death');owner=next(e for e in run.resources('process')
                if e['component']=='worker-child' and e['resource_id']==str(boundary['pid']))
            assert same_process(owner['identity'])
            run.checkpoint('F03','FAULT_ARMED',observations=f03_before)
            os.kill(boundary['pid'],signal.SIGKILL)
            run.event('owned_child_sigkill',component='controller',scenario_id='F03',observations={'child':owner['identity']})
            wait(lambda:ready('claim_death'),'F03 automatic lease recovery after immediate claim death')
            f03_after=state('claim_death');r=intent('claim_death')
            assert r['id']==f03_before['intents'][0]['id'] and r['claim_epoch']==2 and r['recovery_count']==1
            assert r['generation']==f03_before['intents'][0]['generation']
            mark('F03',{'before':f03_before,'after':f03_after,'kill_before_factory':True,'no_manual_requeue':True})
        # Group 6: epoch2 child SIGKILL, natural recovery, duplicate + stale writes.
        api('death')
        def death_window():
            row=intent('death')
            if not row or row['state']!='running' or row['claim_epoch']!=2:return None
            return next((e for e in events() if e['kind']=='death_window' and e.get('intent_id')==row['id'] and e.get('epoch')==2),None)
        window=wait(death_window,'F16 DB running epoch2 and matching fault window')
        current=intent('death');assert current['state']=='running' and current['claim_epoch']==2
        assert state('death')['processing_status']=='processing'
        evidence['snapshots']['F04_F16_processing_before_kill']=state('death')
        child=next(e for e in run.resources('process') if e['resource_id']==str(window['pid']) and e['component']=='worker-child')
        assert same_process(child['identity'])
        run.checkpoint('F16','FAULT_ARMED',observations=state('death'))
        os.kill(window['pid'],signal.SIGKILL)
        run.event('owned_child_sigkill',component='controller',scenario_id='F16',observations={'child':child['identity']})
        wait(lambda:ready('death'),'lease recovery after retry child death')
        final=intent('death');assert final['claim_epoch']==3 and final['recovery_count']==1 and final['id']==current['id']
        duplicate_receipt=_publish(repo.get(UUID(final['id'])))
        run.event('duplicate_receipts',component='controller',scenario_id='C4',intent_uuid=final['id'],
            observations={'task_ids':[duplicate_receipt]})
        wait(lambda:any(e.get('kind')=='task_finished' and e.get('task_id')==duplicate_receipt
            and isinstance(e.get('result'),dict) and e['result'].get('work_intent_id')==final['id']
            and e['result'].get('status')=='not_claimed' for e in events()),'C4 post-recovery duplicate executed')
        assert intent('death')['claim_epoch']==3 and ready('death')
        for case,stage,epoch in [('death','transcript',2),('prep_transient','learning_preparation',1)]:
            row=intent(case,stage);raw=json.loads((directory/f'claim-{row["id"]}-{epoch}.json').read_text())
            stale=ContentClaim(UUID(raw['intent_id']),UUID(raw['video_id']),raw['stage'],raw['generation'],UUID(raw['token']),raw['epoch'],datetime.fromisoformat(raw['lease_expires_at']))
            prior=business(case)
            for attack in ['success','failure']:
                try:
                    if attack=='failure':repo.record_failure(stale,failure_code='unknown_failure',failure_class='unknown',explicit_retry=True)
                    elif stage=='transcript':repo.complete_transcript(stale)
                    else:repo.finish_preparation(stale,status='ready',usable_count=1,support_language_code='vi',failure_code=None)
                    raise AssertionError('Stale authoritative write accepted')
                except StaleContentClaim:pass
                assert business(case)==prior
            evidence['snapshots'][case+'_business_fence']=prior
        # This window is DURING retry execution, not the separate immediate-
        # after-claim F03 window. Never close F03 by relabeling an F04/F16 kill.
        mark('F04,F05,F06,F16,S04',{'same_intent':final['id'],'epoch':3,'recovery_count':1,'both_stage_business_hashes_unchanged':True})
        # Hosted role probes target only actual owned work rows. CAS role proof
        # is retained separately from unchanged A09, not a fake local SQL role.
        security=[];id=final['id']
        sid,aid=str(uuid4()),str(uuid4())
        config['security_session_id'],config['security_activity_id']=sid,aid
        manifest.write_text(json.dumps(config));run.own('activity',aid,observations={'session_id':sid})
        source=rows('learning_objects',video_id=config['videos']['death']['id'])[0]
        db.schema('v3').table('learning_sessions').insert({'id':sid,'user_id':user,'language_code':'en',
            'type':'practice','goal':{'fixture_round':'6B-2F-PHASE2','fixture_run':nonce}}).execute()
        db.schema('v3').table('session_activities').insert({'id':aid,'session_id':sid,'concept_id':source['concept_id'],
            'learning_object_id':source['id'],'activity_type':'mcq','position':1}).execute()
        db.schema('v3').rpc('materialize_session_activity_if_absent',{'p_user_id':user,'p_session_activity_id':aid,
            'p_prompt_payload':{'fixture_nonce':nonce},'p_expected_response_payload':{'fixture_only':True}}).execute()
        activity_hash=digest(rows('session_activities',id=aid))
        for role,credential in [('anon',settings.SUPABASE_KEY),('authenticated',token)]:
            headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+credential,'Content-Profile':'v3','Accept-Profile':'v3'}
            response=httpx.patch(settings.SUPABASE_URL+'/rest/v1/video_work_intents?id=eq.'+id,headers=headers,
                json={'state':'running','generation':999,'claim_epoch':999,'claim_token':str(uuid4()),'lease_expires_at':datetime.now(UTC).isoformat(),
                'recovery_count':999,'failure_class':'unknown','failure_code':'unknown_failure',
                'next_retry_at':datetime.now(UTC).isoformat(),'next_dispatch_at':datetime.now(UTC).isoformat()},timeout=30)
            assert response.status_code in [401,403] and response.json().get('code')=='42501'
            denied=httpx.post(settings.SUPABASE_URL+'/rest/v1/rpc/record_content_work_failure',headers=headers,
                json={'p_intent_id':id,'p_claim_token':str(uuid4()),'p_claim_epoch':3,'p_failure_class':'unknown','p_failure_code':'unknown_failure','p_explicit_retry':True},timeout=30)
            assert denied.status_code in [401,403] and denied.json().get('code')=='42501'
            payload_attack=httpx.patch(settings.SUPABASE_URL+'/rest/v1/session_activities?id=eq.'+aid,headers=headers,
                json={'prompt_payload':{'forged':True},'expected_response_payload':{'forged':True}},timeout=30)
            assert payload_attack.status_code in [401,403] and payload_attack.json().get('code')=='42501'
            cas_attack=httpx.post(settings.SUPABASE_URL+'/rest/v1/rpc/materialize_session_activity_if_absent',headers=headers,
                json={'p_user_id':user,'p_session_activity_id':aid,'p_prompt_payload':{'forged':True},
                    'p_expected_response_payload':{'forged':True}},timeout=30)
            assert cas_attack.status_code in [401,403] and cas_attack.json().get('code')=='42501'
            security.append({'role':role,'table':response.status_code,'rpc':denied.status_code,
                'materialization_table':payload_attack.status_code,'materialization_rpc':cas_attack.status_code,'sqlstate':'42501'})
        assert base.redacted_intent(intent('death'))==base.redacted_intent(final)
        assert digest(rows('session_activities',id=aid))==activity_hash
        mark('F24',{'work_fields_hosted_denials':security,'owned_activity_id':aid,'activity_hash_unchanged':activity_hash})
        if targeted:
            from scripts.content.qualification.audit_phase2_v6b2f import targeted_matrix
            evidence['pre_cleanup_matrix']=targeted_matrix(evidence)
            evidence['persistence_before_cleanup']={case:state(case) for case in config['videos']}
            run.checkpoint('I1-I10','RECOVERY_VERIFIED',observations={'matrix':evidence['pre_cleanup_matrix']})
        evidence['verdict']='LIVE GROUPS PASS — FINAL AUDIT/REGRESSION PENDING';checkpoint('live groups')
    except Exception as exc:
        evidence['verdict']='BLOCKED';evidence['failure_type']=type(exc).__name__
        import traceback
        evidence['failure_frames']=[{'function':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__)]
        checkpoint('failure');raise
    finally:
        stop_errors=[]
        for mode in ['beat','api','worker']:
            try:stop(mode)
            except Exception as exc:stop_errors.append({'mode':mode,'error_type':type(exc).__name__})
        if stop_errors:
            run.event('CLEANUP_PROCESS_STOP_FAILED',component='controller',scenario_id='cleanup',observations={'errors':stop_errors})
            assert not any(h.poll() is None for h in handles.values()), 'Owned writers still alive; refuse DB cleanup'
        evidence['audit_before_cleanup']={case:state(case) for case,v in config['videos'].items() if rows('videos',id=v['id'])}
        if config.get('security_session_id'):
            sid=config['security_session_id'];sessions=rows('learning_sessions',id=sid)
            if sessions:
                assert sessions[0]['user_id']==user and sessions[0]['goal']['fixture_run']==nonce
                assert all(r['id']==config['security_activity_id'] for r in rows('session_activities',session_id=sid))
                evidence['security_persistence_audit']={'activity_id':config['security_activity_id'],
                    'session_id':sid,'payload_hash':digest(rows('session_activities',session_id=sid))}
                db.schema('v3').table('learning_sessions').delete().eq('id',sid).eq('user_id',user).execute()
            assert not rows('session_activities',id=config['security_activity_id'])
        concepts=set()
        for v in config['videos'].values():
            existing=rows('videos',id=v['id'])
            if not existing:continue
            assert existing[0]['metadata'].get('fixture_run')==nonce
            assert all(r['user_id']==user for r in rows('learner_videos',video_id=v['id']))
            concepts.update(r['concept_id'] for r in rows('learning_objects',video_id=v['id']))
            db.schema('v3').table('learning_objects').delete().eq('video_id',v['id']).execute()
            db.schema('v3').table('videos').delete().eq('id',v['id']).execute()
        for id in concepts:
            assert not rows('learning_objects',concept_id=id) and rows('concepts',id=id)[0]['normalized_text']==config['word']
            db.schema('v3').table('concepts').delete().eq('id',id).execute()
        if token:
            out=httpx.post(settings.SUPABASE_URL+'/auth/v1/logout?scope=global',headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+token},timeout=30)
            assert out.status_code in [200,204]
        if user:
            assert db.auth.admin.get_user_by_id(user).user.email==email;db.auth.admin.delete_user(user)
        owned={e['task_id'] for e in events() if e['kind'] in {'published','beat_published','task_started'} and e.get('task_id')}
        owned.update(r for e in run.events() if e.get('event')=='duplicate_receipts' for r in e['observations']['task_ids'])
        for key in broker.scan_iter():
            if broker.type(key)==b'list':
                assert broker.llen(key)<=1000
                for raw in broker.lrange(key,0,999):
                    if message(raw)['id'] in owned:broker.lrem(key,1,raw)
        for tag,raw in broker.hgetall('unacked').items():
            envelope,_,_=json.loads(raw)
            if envelope.get('headers',{}).get('id') in owned:
                assert broker.hget('unacked',tag)==raw;broker.hdel('unacked',tag);broker.zrem('unacked_index',tag)
        after=fingerprint();assert before is None or after==before
        assert not any(rows('videos',id=v['id']) or rows('video_work_intents',video_id=v['id']) for v in config['videos'].values())
        assert not any(u.email==email for u in db.auth.admin.list_users())
        assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity') and e['component'] in {'worker','fastapi','beat','worker-child'})
        assert broker.llen('celery')==broker.hlen('unacked')==broker.zcard('unacked_index')==0
        evidence['cleanup']={'db':0,'auth':0,'queued':0,'unacked':0,'retry_due':0,'shared_unchanged':before==after,'fingerprints_after':after,'no_purge':True}
        try:run.checkpoint('cleanup','CLEANED',observations=evidence['cleanup'])
        finally:
            try:checkpoint('cleanup')
            finally:broker.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['outer','controller-launch','proof','worker','api','beat'])
    p.add_argument('--authorized-development-phase2',action='store_true',required=True)
    p.add_argument('--run',type=Path)
    p.add_argument('--targeted',action='store_true')
    args=p.parse_args()
    selection=['--targeted'] if args.targeted else []
    if args.mode=='outer':
        assert os.name=='nt';run=Run.create(scope='authorized-development')
        path='/mnt/d/DeepLingo/backend/.qualification_runs/'+run.manifest['run_id']
        command=['wsl','-d','Ubuntu','--','/var/tmp/deeplingo-prefork-v6b2fc2-env/bin/python','-m',MODULE,
            'controller-launch','--authorized-development-phase2','--run',path]+selection
        child=subprocess.Popen(command,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL)
        run.event('process_started',component='wsl-launcher',pid=child.pid,start_time=now())
        def drain(name,pipe):
            count=0
            with (run.directory/f'wsl-launcher.{name}.log').open('ab') as log:
                for line in iter(pipe.readline,b''):
                    data=(now()+' '+redact(line.decode(errors='replace'))).encode();amount=min(len(data),max(0,1024*1024-count))
                    if amount:log.write(data[:amount]);log.flush();os.fsync(log.fileno());count+=amount
        readers=[threading.Thread(target=drain,args=(n,s),daemon=True) for n,s in [('stdout',child.stdout),('stderr',child.stderr)]]
        for r in readers:r.start()
        try:code=child.wait(timeout=2460)
        except subprocess.TimeoutExpired:
            checkpoints=[{'scenario_id':e['scenario_id'],'status':e['status'],'timestamp':e['timestamp']}
                for e in run.events() if e.get('event')=='checkpoint'][-5:]
            run.event('WAIT_TIMEOUT',component='wsl-launcher',scenario_id='controller exit',
                observations={'timeout_seconds':2460,'expected_predicate':'owned WSL launcher exits',
                    'last_observed_state':{'pid':child.pid,'last_checkpoints':checkpoints}})
            child.terminate()  # only THIS launcher; never wsl --shutdown / unrelated services
            child.wait(timeout=10)
            raise
        finally:
            for r in readers:r.join(timeout=5)
        run.event('process_exited',component='wsl-launcher',pid=child.pid,exit_time=now(),exit_code=code,signal=None,expected=code==0)
        print(json.dumps({'run_id':run.manifest['run_id'],'exit_code':code}));raise SystemExit(code)
    hosted.guard(True)
    if args.mode=='controller-launch':
        run=Run(args.run);h=launch_service(run,'controller',[sys.executable,'-m',MODULE,'proof','--authorized-development-phase2','--run',str(args.run)]+selection)
        code=wait_for(run,lambda:h.poll() is not None,'owned controller exit',
            diagnose=lambda:{'pid':h.pid,'journal_checkpoints':[{'scenario_id':e['scenario_id'],'status':e['status']}
                for e in run.events() if e.get('event')=='checkpoint'][-5:]},timeout=2400)
        raise SystemExit(h.wait(timeout=1))
    elif args.mode=='proof':proof(args.run,targeted=args.targeted)
    else:actor(args.mode,args.run)


if __name__=='__main__':main()
