"""One authorized development admission with redacted process-boundary timing."""
import argparse
from datetime import UTC,datetime
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from supabase import create_client
from app.platform.config import settings
from app.platform.supabase import supabase_service as db

ROOT=Path(__file__).resolve().parents[3]
DIRECTORY=None


def event(kind,**data):
    with (DIRECTORY/'events.jsonl').open('a',encoding='utf-8') as stream:
        stream.write(json.dumps({'kind':kind,'at':datetime.now(UTC).isoformat(),'monotonic':time.monotonic(),
                                 'pid':os.getpid(),**data})+'\n')


def guard():
    assert settings.ENVIRONMENT=='development'
    assert urlsplit(settings.SUPABASE_URL).hostname=='sqlcckgdfxyrepqawahn.supabase.co'


def actor(config):
    global DIRECTORY
    guard();DIRECTORY=config.parent
    fixture=json.loads(config.read_text())
    from app.modules.identity.infrastructure.jwt_verifier import SupabaseJWTVerifier
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.worker import dispatch as dispatcher
    from app.modules.content.application.library import LearnerLibraryService
    def instrument(owner,name,label):
        original=getattr(owner,name)
        def traced(*args,**kwargs):
            event(label+'_starts')
            try:result=original(*args,**kwargs)
            except Exception as exc:
                event(label+'_errors',error_type=type(exc).__name__);raise
            event(label+'_returns')
            return result
        setattr(owner,name,traced)
    instrument(SupabaseJWTVerifier,'verify','auth')
    instrument(LearnerLibraryService,'_admit','authorized_admission')
    instrument(VideoWorkIntentRepository,'admit','postgres_admission_rpc')
    instrument(VideoWorkIntentRepository,'record_dispatch','postgres_dispatch_metadata')
    instrument(dispatcher,'_publish','celery_publish')
    from app.main import app
    class Timing:
        def __init__(self,application):self.application=application
        async def __call__(self,scope,receive,send):
            target=scope['type']=='http' and scope['method']=='POST' and scope['path']=='/api/v1/v3/learner/me/library/videos'
            if target:event('http_received')
            async def trace_send(message):
                if target and message['type']=='http.response.start':event('http_response_starts',status=message['status'])
                await send(message)
            await self.application(scope,receive,trace_send)
            if target:event('http_finished')
    import uvicorn
    event('configuration',broker_sha256=__import__('hashlib').sha256(settings.REDIS_URL.encode()).hexdigest(),environment=settings.ENVIRONMENT)
    uvicorn.run(Timing(app),host='127.0.0.1',port=18227,log_level='warning')


def proof(resume=None,existing_user=None):
    global DIRECTORY
    guard();DIRECTORY=resume.parent if resume else Path(tempfile.mkdtemp(prefix='deeplingo-v6b2er-'))
    fixture=json.loads(resume.read_text()) if resume else {'nonce':secrets.token_hex(8),'video_id':str(uuid4()),
                                                       'external_id':'r'+secrets.token_hex(5),'round':'6B-2E-R'}
    nonce,video,external=fixture['nonce'],fixture['video_id'],fixture['external_id']
    config=DIRECTORY/'fixture.json';config.write_text(json.dumps(fixture))
    evidence={'project_ref':'sqlcckgdfxyrepqawahn','fixture':fixture,'runtime_directory':str(DIRECTORY)}
    path=ROOT/'docs/architecture/backend/admission-timing-v6b2er.json'
    user=token=None;process=None
    def table(name):return db.schema('v3').table(name)
    try:
        assert not table('video_work_intents').select('id').execute().data
        password=secrets.token_hex(24);email=f'deeplingo.v6b2er.{nonce}@example.invalid'
        if existing_user:
            account=db.auth.admin.get_user_by_id(existing_user).user
            assert account.email==email
            user=str(account.id)
            fixture['user_id']=user;config.write_text(json.dumps(fixture))
            db.auth.admin.update_user_by_id(user,{'password':password})
        else:user=str(db.auth.admin.create_user({'email':email,'password':password,'email_confirm':True}).user.id)
        fixture['user_id']=user;config.write_text(json.dumps(fixture))
        signed=httpx.post(settings.SUPABASE_URL+'/auth/v1/token?grant_type=password',
            headers={'apikey':settings.SUPABASE_KEY},json={'email':email,'password':password},timeout=30)
        assert signed.status_code==200;token=signed.json()['access_token']
        table('videos').insert({'id':video,'source':'youtube','external_video_id':external,
            'original_language_code':'en','title':'Disposable admission timing',
            'metadata':{'fixture_run':nonce,'fixture_round':'6B-2E-R'}}).execute()
        with (DIRECTORY/'api.log').open('ab') as stream:
            process=subprocess.Popen([sys.executable,'-m','scripts.content.qualification.trace_admission_v6b2er','api','--config',str(config)],
                cwd=ROOT,stdout=stream,stderr=stream,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        evidence['owned_api_pid']=process.pid
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            try:
                if httpx.get('http://127.0.0.1:18227/health',timeout=2).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.5)
        headers={'Authorization':'Bearer '+token}
        initialized=httpx.post('http://127.0.0.1:18227/api/v1/v3/learner/me/initialize',headers=headers,
            json={'language_codes':['en'],'create_profile':True},timeout=30)
        assert initialized.status_code==200
        start=time.monotonic();event('client_post_starts')
        try:
            response=httpx.post('http://127.0.0.1:18227/api/v1/v3/learner/me/library/videos',headers=headers,
                json={'url':'https://www.youtube.com/watch?v='+external},timeout=40)
            event('client_receipt',status=response.status_code)
            evidence['http_status']=response.status_code
        except httpx.HTTPError as exc:
            event('client_errors',error_type=type(exc).__name__)
            evidence['client_error_type']=type(exc).__name__
        evidence['client_seconds']=round(time.monotonic()-start,3)
        observer=create_client(settings.SUPABASE_URL,settings.SUPABASE_SERVICE_ROLE_KEY)
        intents=observer.schema('v3').table('video_work_intents').select('*').eq('video_id',video).execute().data
        event('independent_durable_observation',count=len(intents))
        assert len(intents)<=1
        evidence['persisted_intents']=intents
        evidence['persisted_memberships']=observer.schema('v3').table('learner_videos').select('id,user_id,video_id').eq('video_id',video).execute().data
    except Exception as exc:
        evidence['setup_or_audit_failure']={'type':type(exc).__name__,'frames':[{'name':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__)]}
        path.write_text(json.dumps(evidence,indent=2))
        raise
    finally:
        if process and process.poll() is None:process.terminate();process.wait(timeout=20)
        if (DIRECTORY/'events.jsonl').exists():evidence['events']=[json.loads(v) for v in (DIRECTORY/'events.jsonl').read_text().splitlines()]
        path.write_text(json.dumps(evidence,indent=2))
        persisted=table('videos').select('metadata').eq('id',video).execute().data
        assert not persisted or persisted[0]['metadata'].get('fixture_run')==nonce
        table('videos').delete().eq('id',video).execute()
        if token:
            result=httpx.post(settings.SUPABASE_URL+'/auth/v1/logout?scope=global',headers={'apikey':settings.SUPABASE_KEY,'Authorization':'Bearer '+token},timeout=30)
            evidence['logout_status']=result.status_code
        if user:db.auth.admin.delete_user(user)
        assert not table('videos').select('id').eq('id',video).execute().data
        assert not table('video_work_intents').select('id').eq('video_id',video).execute().data
        evidence['cleanup_db_residue']=0
        if 'setup_or_audit_failure' in evidence and 'client_seconds' not in evidence:
            path=ROOT/'docs/architecture/backend/admission-timing-setup-failure-v6b2er.json'
        path.write_text(json.dumps(evidence,indent=2))
        print(json.dumps({'evidence':str(path),'client_error':evidence.get('client_error_type'),'status':evidence.get('http_status'),
                          'durable_intents':len(evidence.get('persisted_intents',[])),'seconds':evidence.get('client_seconds'),'cleanup':0}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['api','proof']);parser.add_argument('--config',type=Path)
    parser.add_argument('--resume',type=Path);parser.add_argument('--existing-user')
    args=parser.parse_args();actor(args.config) if args.mode=='api' else proof(args.resume,args.existing_user)
