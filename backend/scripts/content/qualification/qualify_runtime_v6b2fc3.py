"""Local-only controlled controller/Worker/Beat death diagnostics. No hosted gates."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from uuid import uuid4
from scripts.content.qualification.qualification_runtime_v6b2fc3 import (
    Run,
    ROOT,
    launch,
    launch_service,
    identity,
    same_process,
    stop_owned,
    reconcile,
)


def configure(run):
    if sys.platform!='linux' or run.manifest['scope']!='local-only':raise RuntimeError('Local Linux proof only')
    config=json.loads((run.directory/'local.json').read_text())
    assert config['broker'].startswith('redis://127.0.0.1:')
    os.environ.update(ENVIRONMENT='test',REDIS_URL=config['broker'],SUPABASE_URL=config['supabase_url'],
        SUPABASE_KEY='fixture.local.key',SUPABASE_SERVICE_ROLE_KEY='fixture.local.key',
        AI_PROVIDER='fake',AI_API_KEY='',GEMINI_API_KEY='',OPENAI_API_KEY='')
    return config


def pg_for(config):
    from scripts.content.qualification.compile_content_retry_policy_v6b2e_corrective import (
        PostgreSQL,
    )
    return PostgreSQL(config['pg_runtime'])


def observe(run):
    config=configure(run)
    from redis import Redis
    import httpx
    pg=pg_for(config)
    broker=Redis.from_url(config['broker'],socket_timeout=1,socket_connect_timeout=1)
    try:
        row=pg.data(f"select to_jsonb(i) from v3.video_work_intents i where id='{config['intent']}';")
        ping=broker.ping()
        from app.bootstrap.worker import celery_app
        stats=celery_app.control.inspect(timeout=1).stats() or {}
        parents=[e for e in run.resources('process') if e['component'] in {'worker','beat','fastapi'}]
        alive={e['component']:same_process(e['identity']) for e in parents}
        worker=next(iter(stats.values()),{})
        children=worker.get('pool',{}).get('processes',[])
        for pid in children:
            if not any(r['resource_id']==str(pid) for r in run.resources('process')):
                run.own('process',pid,component='worker-child',identity=identity(pid))
        snapshot={'reachable':bool(ping),'pending':row['state']=='pending','terminal':row['state'] in {'completed','failed'},
             'business_verified':False,'owned_services_alive':all(alive.values()) and len(alive)==3,
             'worker_parent_alive':alive.get('worker',False),'beat_alive':alive.get('beat',False),'fastapi_alive':alive.get('fastapi',False),
             'prefork_children':children,'prefork_capacity':len(children),
             'queued':broker.llen('celery'),'unacked':broker.hlen('unacked'),
             'api_health':httpx.get(config['api_url']+'/health',timeout=2).status_code==200,
             'db_fixture_state':row['state'],'generation':row['generation'],'epoch':row['claim_epoch'],
             'mem_available_kb':int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0]),
             'owned_zombies':sum((identity(int(r['resource_id'])) or {}).get('state')=='Z' for r in run.resources('process'))}
        memory_events=Path('/sys/fs/cgroup/memory.events')
        snapshot['cgroup_memory_events']=dict(line.split() for line in memory_events.read_text().splitlines()) if memory_events.exists() else None
        run.event('health_snapshot',component='sentinel',observations=snapshot)
        return snapshot
    finally:broker.close()


def controller(run,resume=False):
    config=configure(run)
    run.event('controller_started',component='controller',identity=identity(os.getpid()))
    if resume:
        observation=observe(run)
        decision=reconcile(run,observation)
        assert decision=='SAFELY_RESUMABLE'
        run.checkpoint('controller-crash','RECOVERY_VERIFIED',intent_uuid=config['intent'],generation=1,claim_epoch=0)
        return
    commands={'worker':[sys.executable,'-m','scripts.content.run_content_worker'],
              'beat':[sys.executable,'-m','scripts.content.qualification.qualify_runtime_v6b2fc3','beat',str(run.directory)],
              'fastapi':[sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(config['api_port'])]}
    for name,command in commands.items():launch_service(run,name,command)
    end=time.monotonic()+40
    while time.monotonic()<end:
        try:
            observation=observe(run)
            if observation['owned_services_alive'] and observation['prefork_capacity']==2 and observation['api_health']:break
        except Exception as exc:run.event('health_unavailable',component='sentinel',error_type=type(exc).__name__)
        time.sleep(.5)
    else:raise RuntimeError('Local runtime startup deadline')
    run.checkpoint('controller-crash','PRECONDITION_VERIFIED',intent_uuid=config['intent'],generation=1,claim_epoch=0)
    run.checkpoint('controller-crash','FAULT_ARMED')
    while True:time.sleep(1)


def wait(predicate,seconds=45):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        value=predicate()
        if value:return value
        time.sleep(.1)
    raise RuntimeError('Local diagnostic deadline')


def proof(run,pg_runtime,redis_binary):
    assert sys.platform=='linux' and run.manifest['scope']=='local-only'
    from scripts.content.qualification.compile_content_retry_policy_v6b2e_corrective import (
        PostgreSQL,
        NEW,
    )
    from scripts.content.qualification.qualify_prefork_v6b2fc2 import serve_bridge
    pg=PostgreSQL(pg_runtime);pg.reset();pg.sql(NEW.read_text())
    def port():
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));return sock.getsockname()[1]
    redis_port,http_port,api_port=port(),port(),port()
    video,intent=str(uuid4()),str(uuid4())
    config={'pg_runtime':pg_runtime,'broker':f'redis://127.0.0.1:{redis_port}/0',
            'supabase_url':f'http://127.0.0.1:{http_port}','api_url':f'http://127.0.0.1:{api_port}',
            'api_port':api_port,'video':video,'intent':intent}
    (run.directory/'local.json').write_text(json.dumps(config));run.own('file',str(run.directory/'local.json'))
    run.own('video',video);run.own('intent',intent)
    pg.sql(f"insert into v3.videos(id) values('{video}'); insert into v3.video_work_intents(id,video_id,stage,generation) values('{intent}','{video}','transcript',1);")
    run.checkpoint('controller-crash','CREATED',fixture_ids=[video],intent_uuid=intent,generation=1,claim_epoch=0)
    requested=Path(redis_binary)
    assert requested.name=='redis-server' and str(requested.resolve()).startswith('/tmp/deeplingo-prefork-redis.')
    os.environ['LD_LIBRARY_PATH']=str(requested.parents[1]/'lib/x86_64-linux-gnu')
    launch(run,'redis',[str(requested),'--bind','127.0.0.1','--port',str(redis_port),'--save','','--appendonly','no'])
    server=serve_bridge(pg,http_port)
    result={'round':'6B-2F-C3','run_id':run.manifest['run_id'],'private_directory':str(run.directory),
            'hosted_connections':0,'hosted_mutations':0,'production_changes':False,'gates':{},'exits':[]}
    output=ROOT/'docs/architecture/backend/runtime-local-v6b2fc3.json'
    def process(name):return next(e for e in reversed(run.resources('process')) if e['component']==name)
    def exited(name,pid):return next((e for e in run.events() if e.get('event')=='process_exited' and e['component']==name and e['pid']==pid),None)
    try:
        launch(run,'controller',[sys.executable,'-m','scripts.content.qualification.qualify_runtime_v6b2fc3','controller',str(run.directory)])
        wait(lambda:any(e.get('event')=='checkpoint' and e.get('status')=='FAULT_ARMED' for e in run.events()))
        first=process('controller');assert same_process(first['identity'])
        before=observe(run);assert before['prefork_capacity']==2
        (run.directory/f'expected-exit-{first["identity"]["pid"]}').touch()
        os.kill(first['identity']['pid'],signal.SIGKILL)
        death=wait(lambda:exited('controller',first['identity']['pid']))
        assert death['exit_code']==-9 and death['signal']==9 and death['expected'] is True
        run.checkpoint('controller-crash','FAULT_OBSERVED')
        assert observe(run)['owned_services_alive']
        launch(run,'controller',[sys.executable,'-m','scripts.content.qualification.qualify_runtime_v6b2fc3','resume-controller',str(run.directory)])
        wait(lambda:any(e.get('event')=='checkpoint' and e.get('status')=='RECOVERY_VERIFIED' for e in run.events()))
        latest=process('controller');wait(lambda:exited('controller',latest['identity']['pid']))
        assert observe(run)['db_fixture_state']=='pending'
        result['gates']['controller_crash_resume']='PASS'
        result['before_crash']=before
        for component,signum in [('worker',signal.SIGKILL),('beat',signal.SIGTERM)]:
            owner=process(component);assert same_process(owner['identity'])
            run.checkpoint(component+'-exit','FAULT_ARMED',signal=int(signum),expected=True)
            (run.directory/f'expected-exit-{owner["identity"]["pid"]}').touch()
            os.killpg(owner['identity']['pid'],signum)
            record=wait(lambda:exited(component,owner['identity']['pid']))
            assert record['expected']
            if component=='worker':assert record['exit_code']==-9 and record['signal']==9
            else:assert record['exit_code'] in {0,-int(signum)}
            run.checkpoint(component+'-exit','FAULT_OBSERVED')
            result['exits'].append(record);result['gates'][component+'_exit_diagnostic']='PASS'
        # This is diagnosis, NOT a recovery task: no enqueue/status/lease/count edit.
        assert pg.scalar(f"select state||':'||claim_epoch from v3.video_work_intents where id='{intent}';")=='pending:0'
        result['gates']['no_business_repair']='PASS'
        launch(run,'fault',[sys.executable,'-c','import sys; print("diagnostic fault"); sys.exit(17)'])
        fault=wait(lambda:next((e for e in run.events() if e.get('event')=='process_exited' and e['component']=='fault'),None))
        assert fault['exit_code']==17 and not fault['expected']
        result['gates']['unexpected_exit_diagnostic']='PASS'
    finally:
        stop_owned(run)
        server.shutdown();server.server_close()
        # Exact preallocated IDs, isolated cluster, no destructive discovery.
        pg.sql(f"delete from v3.video_work_intents where id='{intent}'; delete from v3.videos where id='{video}';")
        assert pg.scalar(f"select count(*) from v3.video_work_intents where id='{intent}';")=='0'
        run.checkpoint('controller-crash','CLEANED')
        assert not [r for r in run.resources('process') if r.get('identity') and same_process(r['identity'])]
        result['cleanup']={'owned_processes_alive':0,'local_fixture_residue':0,'no_queue_purge':True}
        result['process_ledger']=[e for e in run.events() if e.get('event') in {'process_started','process_exited','resume_decision'}]
        logs=list(run.directory.glob('*.log'))
        assert logs and all(p.stat().st_size<=1024*1024 for p in logs)
        result['gates']['durable_journal_manifest_logs_cleanup']='PASS'
        result['log_sizes']={p.name:p.stat().st_size for p in logs}
        result['verdict']='BLOCKED'  # Promoted only after ALL diagnostics return.
        output.write_text(json.dumps(result,indent=2))
    run.checkpoint('controller-crash','PASS')
    result['verdict']='PASS'
    output.write_text(json.dumps(result,indent=2))
    print(json.dumps({'gates':result['gates'],'cleanup':result['cleanup'],'run_id':result['run_id']}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['proof','controller','resume-controller','beat'])
    parser.add_argument('run_directory',type=Path)
    parser.add_argument('--pg-runtime');parser.add_argument('--redis-binary')
    args=parser.parse_args();run=Run(args.run_directory)
    if args.mode=='proof':
        run.event('process_started',component='qualification-controller',identity=identity(os.getpid()),start_time=__import__('scripts.content.qualification.qualification_runtime_v6b2fc3',fromlist=['now']).now())
        try:proof(run,args.pg_runtime,args.redis_binary)
        except BaseException as exc:
            run.event('process_exited',component='qualification-controller',exit_code=1,signal=None,expected=False,error_type=type(exc).__name__)
            raise
        else:run.event('process_exited',component='qualification-controller',exit_code=0,signal=None,expected=True)
    elif args.mode=='beat':
        configure(run)
        from app.bootstrap.worker import celery_app
        celery_app.Beat(loglevel='WARNING',schedule=str(run.directory/'beat-schedule')).run()
    else:controller(run,args.mode=='resume-controller')


if __name__=='__main__':main()
