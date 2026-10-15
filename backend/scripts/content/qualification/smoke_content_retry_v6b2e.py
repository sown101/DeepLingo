"""Owner-authorized development-only 2E proof; real API/DB/Redis/worker/Beat.

No migrations or policy overrides. Deterministic source/provider ports are scoped
to manifest Videos. Credentials remain process memory; evidence excludes raw tokens.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import hashlib
import json
import logging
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

import httpx
from redis import Redis
from supabase import create_client
from app.platform.config import settings
from app.platform.supabase import supabase_service

ROOT = Path(__file__).resolve().parents[3]
PREFIX = '/api/v1/v3'
BROKER = 'a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe'
RUN = None
DIRECTORY = None
ROLE = None
LOCK = threading.Lock()


def guard():
    assert settings.ENVIRONMENT == 'development'
    assert urlsplit(settings.SUPABASE_URL).hostname == 'sqlcckgdfxyrepqawahn.supabase.co'
    assert hashlib.sha256(settings.REDIS_URL.encode()).hexdigest() == BROKER
    assert supabase_service is not None


def table(name):
    return supabase_service.schema('v3').table(name)


def rows(name, **filters):
    query = table(name).select('*')
    for key, value in filters.items():
        query = query.eq(key, str(value))
    return query.execute().data or []


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def redacted_intent(value):
    result = dict(value)
    token = result.pop('claim_token',None)
    result['token_fingerprint'] = hashlib.sha256(str(token).encode()).hexdigest()[:16] if token else None
    return result


def event(kind, **data):
    with LOCK:
        with (DIRECTORY / f'{ROLE}-{os.getpid()}-events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(dict(at=datetime.now(UTC).isoformat(),kind=kind,pid=os.getpid(),role=ROLE,**data))+'\n')


def events():
    result=[]
    for file in DIRECTORY.glob('*-events.jsonl'):
        for line in file.read_text().splitlines():
            result.append(json.loads(line))
    return sorted(result,key=lambda x:x['at'])


def case_for(video_id):
    return next((k for k,v in RUN['videos'].items() if v['id']==str(video_id)),None)


def snapshot(case):
    identity=RUN['videos'][case]['id']
    video=rows('videos',id=identity)[0]
    return {'at':datetime.now(UTC).isoformat(),'video_id':identity,
        'processing_status':video['processing_status'],'learning_status':video['learning_status'],
        'processing_retryable':video['processing_retryable'],'learning_retryable':video['learning_retryable'],
        'intents':[redacted_intent(i) for i in rows('video_work_intents',video_id=identity)],
        'object_ids':[i['id'] for i in rows('learning_objects',video_id=identity)]}


def install():
    from app.bootstrap.wiring import content as factory, content as learning_factory
    from app.modules.content.worker import dispatch as dispatcher
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.domain.ingestion import SourceTranscriptTrack, SourceTranscriptSegment
    from app.modules.content.domain.extraction import LLMCandidateResponse
    from app.modules.content.domain.knowledge import LLMLearningObjectEnrichment
    from app.modules.content.worker import tasks as worker
    from app.modules.content.api import library as v3_library
    from celery.signals import task_prerun,task_postrun
    local=threading.local()
    class ThreadClient:
        def __getattr__(self,name):
            if not hasattr(local,'client'):
                local.client=create_client(settings.SUPABASE_URL,settings.SUPABASE_SERVICE_ROLE_KEY)
            return getattr(local.client,name)
    if ROLE=='worker':
        worker.supabase_service=ThreadClient()
    original_ingestion=factory.build_content_ingestion_service
    original_preparation=learning_factory.build_learning_content_preparation_service
    word=RUN['word']
    source_text=f'The {word} denotes a disposable retry token.'

    def fault(claim):
        case=case_for(claim.video_id)
        assert case is not None, 'Nonmanifest work must not execute in proof actor'
        event('external_started',case=case,stage=claim.stage,epoch=claim.epoch,generation=claim.generation)
        if case=='death' and claim.stage=='transcript' and claim.epoch==2:
            event('death_window',case=case,epoch=2)
            time.sleep(600)  # controller terminates ONLY this actor after committed claim
        if case in {'transient','broker','death'} and claim.stage=='transcript' and claim.epoch==1:
            raise TimeoutError('synthetic safe timeout')
        if case=='prep_transient' and claim.stage=='learning_preparation' and claim.epoch==1:
            raise TimeoutError('synthetic safe timeout')
        if (case=='transcript_exhaust' and claim.stage=='transcript') or (case=='preparation_exhaust' and claim.stage=='learning_preparation'):
            if not (DIRECTORY/'repair-exhaust').exists():
                raise TimeoutError('synthetic safe timeout')
        if case=='permanent' and claim.stage=='transcript':
            raise ValueError('synthetic trusted validation rejection')
        if case=='unknown' and claim.stage=='transcript' and not (DIRECTORY/'repair-unknown').exists():
            raise RuntimeError('synthetic unclassified fault')

    class Source:
        def __init__(self,delegate,claim=None):
            self.delegate,self.claim=delegate,claim
        def __getattr__(self,name):
            return getattr(self.delegate,name)
        def get_original_transcript(self,external_video_id,language_code):
            assert external_video_id in {v['external_id'] for v in RUN['videos'].values()}
            assert self.claim is not None
            fault(self.claim)
            return SourceTranscriptTrack(language_code='en',is_original=True,
                provider_metadata={'fixture_run':RUN['nonce']},segments=[SourceTranscriptSegment(
                    sequence_number=1,start_seconds=0,duration_seconds=3,text=source_text)])

    class Candidates:
        provider_name,model_name='guarded_6b2e','deterministic'
        def __init__(self,claim): self.claim=claim
        def generate_structured(self,prompt,**kwargs):
            fault(self.claim)
            assert word in prompt
            if case_for(self.claim.video_id)=='malformed':
                return LLMCandidateResponse.model_validate({'candidates':'invalid structured array'})
            return LLMCandidateResponse.model_validate({'candidates':[{
                'surface_form':word,'normalized_form':word,'sense_gloss':'disposable retry token '+RUN['nonce'],
                'sense_evidence':source_text,'candidate_type':'WORD','learning_unit':'reusable','grammar_key':None,'surface_occurrence_index':1,'confidence':1.0}]})

    class Enrichment:
        provider_name,model_name='guarded_6b2e','deterministic'
        def enrich(self,prompt):
            assert word in prompt
            return LLMLearningObjectEnrichment.model_validate({'sense_id':None,'contextual_meaning':'Disposable grounded token.',
                'explanation':'The exact source names a disposable token.',
                'difficulty':{'framework':'CEFR','level':'A1','score':0.1,'confidence':1.0},
                'learning_value':{'score':0.5,'confidence':1.0},'confidence':1.0})

    def ingestion(client,*,claim=None):
        service=original_ingestion(client,claim=claim)
        if claim:
            assert case_for(claim.video_id) is not None
            service.transcript_provider=Source(service.transcript_provider,claim)
        return service
    def preparation(client,*,claim=None):
        assert case_for(claim.video_id) is not None
        service=original_preparation(client,claim=claim)
        service.resolution.extraction.extraction.provider=Candidates(claim)
        service.enrichment.provider=Enrichment()
        return service
    worker.build_content_ingestion_service=ingestion
    worker.build_learning_content_preparation_service=preparation
    v3_library.build_content_ingestion_service=ingestion
    old_claim=VideoWorkIntentRepository.claim
    def acquire(repo,identity,**kw):
        owner=old_claim(repo,identity,**kw)
        if owner:
            assert case_for(owner.video_id) is not None
            event('claim',case=case_for(owner.video_id),intent_id=str(identity),stage=owner.stage,
                epoch=owner.epoch,generation=owner.generation,
                token_fingerprint=hashlib.sha256(owner.token.bytes).hexdigest()[:16])
        return owner
    VideoWorkIntentRepository.claim=acquire
    old_admit=VideoWorkIntentRepository.admit
    def admit(repo,**kw):
        case=case_for(kw['video_id'])
        if case in {'cap49','cap50'} and (DIRECTORY/'cap-race').exists():
            (DIRECTORY/f'cap-ready-{ROLE}').touch()
            deadline=time.monotonic()+15
            while not all((DIRECTORY/f'cap-ready-{role}').exists() for role in ['apiA','apiB']):
                if time.monotonic()>deadline: raise RuntimeError('Independent API barrier deadline')
                time.sleep(.02)
            event('admission_race_entered',case=case)
        return old_admit(repo,**kw)
    VideoWorkIntentRepository.admit=admit
    old_publish=dispatcher._publish
    def publish(intent):
        case=case_for(intent.video_id)
        assert case is not None
        if ROLE.startswith('api') and case.startswith('cap'):
            event('cap_publication_suppressed',case=case)
            raise ConnectionError('fixture cap admission has no executor')
        if ROLE=='worker' and case=='broker' and intent.stage=='transcript':
            current=rows('video_work_intents',id=intent.id)[0]
            if current['claim_epoch']==1 and not (DIRECTORY/'broker-failed').exists():
                (DIRECTORY/'broker-failed').touch()
                event('retry_publish_failed',case=case,intent_id=str(intent.id),epoch=1)
                raise ConnectionError('synthetic scoped broker publication loss')
        result=old_publish(intent)
        event('published',case=case,stage=intent.stage,intent_id=str(intent.id),task_id=result)
        return result
    dispatcher._publish=publish
    @task_prerun.connect(weak=False)
    def started(task_id=None,task=None,args=None,**kwargs):
        event('task_started',task_id=task_id,task=task.name)
    @task_postrun.connect(weak=False)
    def finished(task_id=None,task=None,retval=None,**kwargs):
        event('task_finished',task_id=task_id,task=task.name,result=retval if isinstance(retval,dict) else None)


def serve(mode,config):
    global RUN,DIRECTORY,ROLE
    guard()
    ROLE=mode; DIRECTORY=Path(config).parent; RUN=json.loads(Path(config).read_text())
    assert RUN['round']=='6B-2E' and RUN['project_ref']=='sqlcckgdfxyrepqawahn'
    install()
    logging.getLogger('httpx').setLevel(logging.WARNING)
    event('actor_started')
    if mode.startswith('api'):
        import uvicorn
        from app.main import app
        uvicorn.run(app,host='127.0.0.1',port=18225 if mode=='apiA' else 18226,log_level='warning')
    else:
        from app.bootstrap.worker import celery_app
        if mode=='worker':
            assert celery_app.conf.worker_concurrency==2 and celery_app.conf.worker_prefetch_multiplier==1
            celery_app.worker_main(['worker','--pool=threads','--concurrency=2','--prefetch-multiplier=1',
                '--hostname=v6b2e-proof@%h','--loglevel=WARNING'])
        else:
            celery_app.Beat(loglevel='WARNING',schedule=str(DIRECTORY/'beat-schedule')).run()


def proof(output,resume=None,remaining=False):
    global RUN,DIRECTORY,ROLE
    guard(); ROLE='controller'; DIRECTORY=Path(resume).parent if resume else Path(tempfile.mkdtemp(prefix='deeplingo-v6b2e-'))
    nonce=json.loads(Path(resume).read_text())['nonce'] if resume else secrets.token_hex(8)
    cases=[f'cap{i}' for i in range(51)]+['transient','prep_transient','transcript_exhaust',
        'preparation_exhaust','permanent','unknown','malformed','healthy','broker','death']
    RUN=json.loads(Path(resume).read_text()) if resume else {'round':'6B-2E','project_ref':'sqlcckgdfxyrepqawahn','nonce':nonce,
        'word':'retrytoken'+''.join(chr(97+int(c,16)) for c in nonce),
        'videos':{case:{'id':str(uuid4()),'external_id':'e'+secrets.token_hex(5)} for case in cases}}
    config=DIRECTORY/'fixture.json'
    if not resume: config.write_text(json.dumps(RUN))
    processes={}; streams=[]; users=[]; tokens=[]; created=[]
    evidence={'project_ref':RUN['project_ref'],'run':nonce,'gates':{},'audits':{},'processes':[],
        'runtime_directory':str(DIRECTORY),
        'topology_scope':'single threads worker concurrency2/prefetch1; NOT hard-time-limit qualification'}
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.domain.work_claims import ContentClaim, StaleContentClaim
    repo=VideoWorkIntentRepository(supabase_service)
    def checkpoint():
        evidence['events']=events()
        output.write_text(json.dumps(evidence,indent=2))
    def start(mode,short=False):
        stream=(DIRECTORY/f'{mode}-{len(streams)}.log').open('ab'); streams.append(stream)
        env=os.environ.copy()
        if short:
            env.update(CONTENT_WORK_SHORT_LEASE_PROOF='true',CONTENT_WORK_LEASE_SECONDS='15')
        process=subprocess.Popen([sys.executable,'-m','scripts.content.qualification.smoke_content_retry_v6b2e',mode,'--config',str(config)],
            cwd=ROOT,env=env,stdout=stream,stderr=stream,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        processes[mode]=process; evidence['processes'].append({'mode':mode,'pid':process.pid,'short_lease':short})
    def stop(mode):
        process=processes.get(mode)
        if process and process.poll() is None:
            process.terminate(); process.wait(timeout=20)
    def wait(predicate,label,timeout=1200):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            value=predicate()
            if value: return value
            if time.monotonic()>end: break
            time.sleep(2)
        raise RuntimeError('Gate timed out: '+label)
    def api(case,mode='apiA',expected=202,token=None,path=None):
        response=httpx.post(f'http://127.0.0.1:{18225 if mode=="apiA" else 18226}'+PREFIX+
            (path or '/learner/me/library/videos'),headers={'Authorization':'Bearer '+(token or tokens[0])},
            json=None if path else {'url':'https://www.youtube.com/watch?v='+RUN['videos'][case]['external_id']},timeout=40)
        assert response.status_code==expected,(case,response.status_code)
        return response.json()
    def intent(case,stage):
        values=[i for i in rows('video_work_intents',video_id=RUN['videos'][case]['id']) if i['stage']==stage]
        return max(values,key=lambda i:i['generation']) if values else None
    def ready(case):
        s=snapshot(case)
        latest={stage:max((i for i in s['intents'] if i['stage']==stage),key=lambda i:i['generation'],default=None)
                for stage in ['transcript','learning_preparation']}
        return s if s['learning_status']=='ready' and all(i and i['state']=='completed' for i in latest.values()) else None
    def delete_videos(identities):
        for identity in identities:
            persisted=rows('videos',id=identity)
            assert not persisted or persisted[0]['metadata'].get('fixture_run')==nonce
            assert all(i['user_id'] in users for i in rows('learner_videos',video_id=identity))
            table('learning_objects').delete().eq('video_id',identity).execute()
            table('videos').delete().eq('id',identity).execute()
    try:
        existing=table('video_work_intents').select('*').execute().data or []
        assert not existing if not resume else all(i['video_id'] in {v['id'] for v in RUN['videos'].values()} for i in existing)
        if resume:
            created.extend(v['id'] for v in RUN['videos'].values() if rows('videos',id=v['id']))
            evidence['audits']['interrupted_retry']=snapshot('transient')
            assert intent('transient','transcript')['claim_epoch']==1 and intent('transient','transcript')['state']=='pending'
        for label in ['a','b']:
            password=secrets.token_hex(24); email=f'deeplingo.v6b2e.{nonce}.{label}@example.invalid'
            existing_users=[u for u in supabase_service.auth.admin.list_users() if u.email==email] if resume else []
            assert len(existing_users)<=1
            auth=(supabase_service.auth.admin.update_user_by_id(str(existing_users[0].id),{'password':password}) if existing_users
                  else supabase_service.auth.admin.create_user({'email':email,'password':password,'email_confirm':True}))
            users.append(str(auth.user.id))
            signed=httpx.post(settings.SUPABASE_URL+'/auth/v1/token?grant_type=password',
                headers={'apikey':settings.SUPABASE_KEY},json={'email':email,'password':password},timeout=30)
            assert signed.status_code==200
            tokens.append(signed.json()['access_token'])
        start('apiA'); start('apiB')
        for port in [18225,18226]:
            def health(port=port):
                try:return httpx.get(f'http://127.0.0.1:{port}/health',timeout=2).status_code==200
                except httpx.HTTPError:return False
            wait(health,'API startup',30)
        for token in tokens:
            response=httpx.post('http://127.0.0.1:18225'+PREFIX+'/learner/me/initialize',
                headers={'Authorization':'Bearer '+token},json={'language_codes':['en'],'create_profile':True},timeout=30)
            assert response.status_code==200
        # Actual hosted Data API roles, not catalog-only qualification.
        rpc_args={'p_intent_id':str(uuid4()),'p_claim_token':str(uuid4()),'p_claim_epoch':1,
            'p_failure_class':'unknown','p_failure_code':'unknown_failure','p_explicit_retry':True}
        security=[]
        for label,token in ([] if remaining else [('anon',settings.SUPABASE_KEY),('authenticated',tokens[0])]):
            headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+token,'Content-Profile':'v3','Accept-Profile':'v3'}
            response=httpx.post(settings.SUPABASE_URL+'/rest/v1/rpc/record_content_work_failure',headers=headers,json=rpc_args,timeout=30)
            assert response.status_code in [401,403] and response.json().get('code')=='42501',(label,response.status_code,response.json().get('code'))
            patched=httpx.patch(settings.SUPABASE_URL+'/rest/v1/video_work_intents?id=eq.'+rpc_args['p_intent_id'],
                headers=headers,json={'claim_epoch':999,'generation':999,'state':'running','failure_class':'transient','failure_code':'transient_timeout','next_retry_at':datetime.now(UTC).isoformat()},timeout=30)
            assert patched.status_code in [401,403] and patched.json().get('code')=='42501'
            security.append({'role':label,'rpc':response.status_code,'table':patched.status_code,'sqlstate':'42501'})
        if not remaining:
            try:
                supabase_service.schema('v3').rpc('fail_claimed_content_work',{
                    'p_intent_id':rpc_args['p_intent_id'],'p_claim_token':rpc_args['p_claim_token'],
                    'p_claim_epoch':1,'p_failure_code':'processing_failed','p_retryable':False,'p_retry_delay':None}).execute()
                raise AssertionError('Old failure writer accepted')
            except Exception as exc: assert getattr(exc,'code',None)=='42501'
        evidence['gates']['hosted_security']=security if not remaining else {'preserved_prior_proof':'content-retry-live-v6b2e.json'}
        checkpoint()
        if resume:
            start('worker');start('beat')
            evidence['audits']['resumed_retry']=wait(lambda:ready('transient'),'durable retry after interrupted processes')
            assert intent('transient','transcript')['claim_epoch']==2
            evidence['gates']['worker_beat_real_restart']=True
            checkpoint();stop('beat');stop('worker')
        for case,fixture in RUN['videos'].items():
            if rows('videos',id=fixture['id']): continue
            table('videos').insert({'id':fixture['id'],'source':'youtube','external_video_id':fixture['external_id'],
                'original_language_code':'en','title':'Disposable 6B-2E '+case,
                'metadata':{'fixture_run':nonce,'fixture_round':'6B-2E'}}).execute()
            created.append(fixture['id'])
        for i in range(49): api(f'cap{i}')
        assert len(table('video_work_intents').select('id').in_('state',['pending','dispatched','running']).execute().data)==49
        for role in ['apiA','apiB']:
            (DIRECTORY/f'cap-ready-{role}').unlink(missing_ok=True)
        (DIRECTORY/'cap-race').touch(); barrier=threading.Barrier(2)
        def race(pair):
            case,mode=pair; barrier.wait(timeout=10)
            response=httpx.post(f'http://127.0.0.1:{18225 if mode=="apiA" else 18226}'+PREFIX+'/learner/me/library/videos',
                headers={'Authorization':'Bearer '+tokens[0]},json={'url':'https://www.youtube.com/watch?v='+RUN['videos'][case]['external_id']},timeout=40)
            return case,response.status_code,response.json()
        with ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(race,[('cap49','apiA'),('cap50','apiB')]))
        (DIRECTORY/'cap-race').unlink()
        assert sorted(r[1] for r in result)==[202,503]
        loser=next(r[0] for r in result if r[1]==503)
        assert next(r[2] for r in result if r[1]==503)['detail']['code']=='content_backlog_full'
        assert not rows('learner_videos',video_id=RUN['videos'][loser]['id']) and not rows('video_work_intents',video_id=RUN['videos'][loser]['id'])
        assert len(table('video_work_intents').select('id').in_('state',['pending','dispatched','running']).execute().data)==50
        api('cap0')
        owned=repo.claim(UUID(intent('cap0','transcript')['id']))
        assert owned and repo.record_failure(owned,failure_class='permanent',failure_code='validation_failed',explicit_retry=False)=='failed'
        api(loser)
        evidence['gates']['admission_cap']={'results':[{'case':r[0],'status':r[1]} for r in result],
            'maximum_active':50,'rejected_partial_rows':0,'reuse_at_cap':True,'terminal_releases_capacity':True}
        evidence['audits']['cap']=[snapshot(f'cap{i}') for i in range(51)]
        checkpoint()
        delete_videos([RUN['videos'][f'cap{i}']['id'] for i in range(51)])
        start('worker'); start('beat')
        from app.bootstrap.worker import celery_app
        info=wait(lambda:celery_app.control.inspect(timeout=2).stats(),'worker stats',40)
        queues=celery_app.control.inspect(timeout=2).active_queues()
        stats=next(iter(info.values()))
        assert stats['pool']['max-concurrency']==2 and stats['prefetch_count']==2
        assert len(queues)==1 and next(iter(queues.values()))[0]['name']=='celery'
        evidence['gates']['topology']={'concurrency':2,'prefetch_multiplier':1,'prefetch_count':2,'pool':stats['pool']['implementation'],'queue':'celery'}
        core=['transient','prep_transient','transcript_exhaust','preparation_exhaust','permanent','unknown','malformed','healthy','broker']
        if not resume and not remaining:
            api('transient')
            wait(lambda:(intent('transient','transcript') or {}).get('failure_class')=='transient','transient schedule')
            evidence['audits']['before_restart']=snapshot('transient');checkpoint()
            stop('beat');stop('worker')
            start('worker');start('beat')
            evidence['gates']['worker_beat_real_restart']=True
        if not remaining:
            evidence['audits']['transient']=wait(lambda:ready('transient'),'restarted durable retry')
        else:
            evidence['gates']['worker_beat_real_restart']={'preserved_prior_proof':'content-retry-live-v6b2e.json'}
        for case in core[1:]: api(case)
        for case in (['prep_transient','healthy','broker'] if remaining else ['transient','prep_transient','healthy','broker']):
            evidence['audits'][case]=wait(lambda case=case:ready(case),case+' terminal')
        assert (DIRECTORY/'broker-failed').exists()
        evidence['gates']['broker_loss_retry_recovered']=True
        for case,stage,budget in [('transcript_exhaust','transcript',4),('preparation_exhaust','learning_preparation',3),
            ('permanent','transcript',1),('unknown','transcript',1),('malformed','learning_preparation',1)]:
            def failed(case=case,stage=stage):
                value=intent(case,stage)
                return value if value and value['state']=='failed' else None
            terminal=wait(failed,case+' failure')
            assert terminal['claim_epoch']==budget and terminal['generation']==1
            evidence['audits'][case]=snapshot(case)
            checkpoint()
        # One additional unchanged 60s reconciler cycle after final exhaustion.
        count=len([e for e in events() if e['kind']=='task_finished' and e['task']=='deeplingo.reconcile_content_work_intents'])
        wait(lambda:len([e for e in events() if e['kind']=='task_finished' and e['task']=='deeplingo.reconcile_content_work_intents'])>count,'extra Beat cycle')
        for case,stage in [('transcript_exhaust','transcript'),('preparation_exhaust','learning_preparation'),('permanent','transcript'),('unknown','transcript'),('malformed','learning_preparation')]:
            assert redacted_intent(intent(case,stage))==next(i for i in evidence['audits'][case]['intents'] if i['stage']==stage)
        evidence['gates']['finite_budget_no_resurrection']={'transcript':4,'preparation':3,'extra_cycle':True}
        evidence['gates']['permanent_unknown_malformed_terminal']=True
        healthy_end=max(e['at'] for e in events() if e['kind']=='task_finished' and (e.get('result') or {}).get('video_id')==RUN['videos']['healthy']['id'])
        assert datetime.fromisoformat(healthy_end)<datetime.fromisoformat(intent('transcript_exhaust','transcript')['completed_at'])
        evidence['gates']['poison_vs_healthy']=True
        # Explicit retry and wrong owner through authenticated normal API.
        for case,repair in [('transcript_exhaust','repair-exhaust'),('unknown','repair-unknown')]:
            association=rows('learner_videos',video_id=RUN['videos'][case]['id'])[0]
            path='/learner/me/library/videos/'+association['id']+'/retry'
            api(case,path=path,token=tokens[1],expected=404)
            old=intent(case,'transcript'); (DIRECTORY/repair).touch()
            api(case,path=path)
            assert rows('video_work_intents',id=old['id'])[0]==old
            newer=intent(case,'transcript')
            assert newer['generation']==2 and newer['id']!=old['id']
            wait(lambda:ready(case),case+' explicit retry')
        permanent_item=rows('learner_videos',video_id=RUN['videos']['permanent']['id'])[0]
        api('permanent',path='/learner/me/library/videos/'+permanent_item['id']+'/retry',expected=409)
        evidence['gates']['authorized_fresh_generation_history']=True
        checkpoint()
        # Retry claim death: only this fixture is executing now.
        stop('beat');stop('worker');start('worker',short=True);start('beat',short=True)
        api('death')
        wait(lambda:any(e['kind']=='death_window' for e in events()),'retry claim death window')
        current=intent('death','transcript')
        assert current['claim_epoch']==2 and current['state']=='running'
        stale=ContentClaim(UUID(current['id']),UUID(current['video_id']),current['stage'],current['generation'],
            UUID(current['claim_token']),current['claim_epoch'],datetime.fromisoformat(current['lease_expires_at']))
        stop('worker');start('worker',short=True)
        wait(lambda:ready('death'),'automatic postdeath retry recovery')
        assert intent('death','transcript')['claim_epoch']==3 and intent('death','transcript')['recovery_count']==1
        try:repo.record_failure(stale,failure_class='unknown',failure_code='unknown_failure',explicit_retry=True);raise AssertionError('Stale death owner accepted')
        except StaleContentClaim:pass
        evidence['gates']['worker_death_retry_fenced']=True
        evidence['audits']['death']=snapshot('death')
        evidence['audits']['final']={case:snapshot(case) for case in core+['death']}
        evidence['verdict']='PASS'
    except Exception as exc:
        evidence['verdict']='BLOCKED'
        import traceback
        evidence['failure']={'type':type(exc).__name__,'frames':[{'function':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__)]}
        checkpoint()
        raise
    finally:
        stop('beat');stop('apiA');stop('apiB');stop('worker')
        evidence['events']=events()
        # Redacted final persistence audit BEFORE deleting fixtures, including failure path.
        evidence['audit_before_cleanup']={case:snapshot(case) for case,v in RUN['videos'].items() if rows('videos',id=v['id'])}
        concepts=set()
        for identity in created:
            concepts.update(i['concept_id'] for i in rows('learning_objects',video_id=identity))
        delete_videos(created)
        for identity in concepts:
            assert not rows('learning_objects',concept_id=identity)
            concept=rows('concepts',id=identity)[0]
            assert concept['normalized_text']==RUN['word']
            table('concepts').delete().eq('id',identity).execute()
        for user,token in zip(users,tokens):
            httpx.post(settings.SUPABASE_URL+'/auth/v1/logout?scope=global',headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+token},timeout=30)
        for user in users: supabase_service.auth.admin.delete_user(user)
        assert not any(rows('videos',id=i) or rows('video_work_intents',video_id=i) for i in created)
        assert not any(rows('learner_videos',user_id=i) or rows('profiles',id=i) for i in users)
        evidence['cleanup']={'db_residue':0,'users':users,'videos':created,'concepts':sorted(concepts),'only_owned_processes_stopped':True}
        output.write_text(json.dumps(evidence,indent=2))
        for stream in streams:stream.close()
        print(json.dumps({'verdict':evidence['verdict'],'evidence':str(output),'runtime_directory':str(DIRECTORY),'cleanup':True}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['proof','apiA','apiB','worker','beat'])
    parser.add_argument('--config')
    parser.add_argument('--resume',type=Path)
    parser.add_argument('--remaining',action='store_true')
    parser.add_argument('--output',type=Path,default=ROOT/'docs/architecture/backend/content-retry-live-v6b2e.json')
    args=parser.parse_args()
    proof(args.output,args.resume,args.remaining) if args.mode=='proof' else serve(args.mode,args.config)
