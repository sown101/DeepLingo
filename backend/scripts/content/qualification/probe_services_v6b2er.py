"""Owned real Worker/Beat recovery probe, no content fixtures or schema changes."""
import argparse
from datetime import UTC,datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from redis import Redis
from app.platform.config import settings
from app.bootstrap.worker import celery_app
from app.platform.supabase import supabase_service as db
from scripts.content.qualification.diagnose_broker_v6b2er import ROOT, config


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--actor',choices=['worker','beat']);parser.add_argument('--runtime',type=Path)
    args=parser.parse_args();identity=config(args.actor or 'controller')
    if args.actor:
        if args.actor=='worker':
            from celery.signals import task_postrun
            @task_postrun.connect(weak=False)
            def completed(task_id=None,task=None,retval=None,**kwargs):
                if task.name=='deeplingo.reconcile_content_work_intents':
                    with (args.runtime/'beat-results.jsonl').open('a') as stream:
                        stream.write(json.dumps({'task_id':task_id,'at':datetime.now(UTC).isoformat(),'result':retval})+'\n')
            celery_app.worker_main(['worker','--pool=threads','--concurrency=2','--prefetch-multiplier=1',
                                   '--hostname=v6b2er-connectivity@%h','--loglevel=WARNING'])
        else:celery_app.Beat(loglevel='WARNING',schedule=str(args.runtime/'beat-schedule')).run()
        return
    runtime=Path(tempfile.mkdtemp(prefix='deeplingo-v6b2er-services-'))
    result={'config':identity,'processes':[],'runtime_directory':str(runtime),'started_at':datetime.now(UTC).isoformat()}
    processes=[];logs=[]
    def start(role):
        stream=(runtime/f'{role}.log').open('ab');logs.append(stream)
        process=subprocess.Popen([sys.executable,'-m','scripts.content.qualification.probe_services_v6b2er','--actor',role,'--runtime',str(runtime)],
            cwd=ROOT,stdout=stream,stderr=stream,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        processes.append(process);result['processes'].append({'role':role,'pid':process.pid})
    try:
        broker=Redis.from_url(settings.REDIS_URL,socket_timeout=5,socket_connect_timeout=5,retry_on_timeout=False)
        assert broker.ping();result['ping_before']=True
        assert not db.schema('v3').table('video_work_intents').select('id').execute().data
        keys=list(broker.scan_iter(count=100));assert len(keys)<=1000
        assert not any(broker.llen(k) for k in keys if broker.type(k)==b'list') and broker.hlen('unacked')==0
        start('worker');start('beat')
        with celery_app.connection_for_write(connect_timeout=2,transport_options={
                **celery_app.conf.broker_transport_options,'socket_connect_timeout':2,'socket_timeout':2,
                'max_retries':0,'retry_on_timeout':False}) as connection:
            inspect=celery_app.control.inspect(timeout=2,connection=connection)
            end=time.monotonic()+45;stats=None
            while time.monotonic()<end:
                stats=inspect.stats()
                if stats:break
                time.sleep(2)
            assert stats,'Worker did not respond'
            assert len(stats)==1 and next(iter(stats)).startswith('v6b2er-connectivity@')
            state=next(iter(stats.values()))
            assert state['pool']['max-concurrency']==2 and state['prefetch_count']==2
            result['stats']={'node':next(iter(stats)),'pool':state['pool'],'prefetch_count':state['prefetch_count']}
            result['queues']=inspect.active_queues();result['active']=inspect.active()
            result['reserved']=inspect.reserved();result['scheduled']=inspect.scheduled()
            end=time.monotonic()+90
            while time.monotonic()<end and not (runtime/'beat-results.jsonl').exists():time.sleep(1)
            assert (runtime/'beat-results.jsonl').exists(),'No actual Beat tick received'
            result['beat_results']=[json.loads(v) for v in (runtime/'beat-results.jsonl').read_text().splitlines()]
            assert all(v['result']=={'recovered':0,'scanned':0,'dispatched':0} for v in result['beat_results'])
        result['ping_after']=broker.ping();result['verdict']='PASS'
    except Exception as exc:result['verdict']='BLOCKED';result['error_type']=type(exc).__name__
    finally:
        for process in reversed(processes):
            if process.poll() is None:process.terminate();process.wait(timeout=20)
        for stream in logs:stream.close()
        result['owned_processes_stopped']=True
        result['finished_at']=datetime.now(UTC).isoformat()
        path=ROOT/'docs/architecture/backend/services-connectivity-v6b2er.json'
        path.write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
    if result['verdict']!='PASS':raise SystemExit(1)


if __name__=='__main__':main()
