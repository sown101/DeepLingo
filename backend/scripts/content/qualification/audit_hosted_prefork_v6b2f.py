"""Independent read-only audit of saved hosted proof and broker/DB cleanup.

Does not run content, edit DB or clear Redis. Public output excludes tokens/logs.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from scripts.content.qualification.qualify_hosted_prefork_v6b2f import guard, source_hash
    guard(True)
    from app.platform.config import settings
    from app.platform.supabase import supabase_service as db
    from redis import Redis
    from app.bootstrap.worker import celery_app
    evidence=json.loads(args.evidence.read_text())
    directory=Path(evidence['runtime_directory'])
    from scripts.content.qualification.qualification_runtime_v6b2fc3 import PRIVATE
    assert (directory.parent==Path('/tmp') and directory.name.startswith('deeplingo-hosted-prefork-')) or directory.parent==PRIVATE
    assert evidence['source_sha256']==source_hash()
    old_log=directory/'worker.log'
    log=old_log.read_text(errors='replace') if old_log.exists() else '\n'.join(p.read_text(errors='replace') for p in directory.glob('worker-*.stderr.log'))
    events=sorted([json.loads(line) for path in directory.glob('*-events.jsonl')
                   for line in path.read_text().splitlines()],key=lambda e:e['at'])
    kills=[]
    for line in log.splitlines():
        matched=re.search(r'Process .*?pid:(\d+)\)? exited with .*(?:SIGKILL|signal 9)',line)
        if matched: kills.append({'pid':int(matched[1]),'timestamp':line.split(']')[0].lstrip('[')})
    result={'project_ref':'sqlcckgdfxyrepqawahn','source_sha256':source_hash(),
            'topology':evidence.get('topology'),'actual_hard_kills':kills,
            'gates':evidence['gates'],'verdict':evidence['verdict']}
    if evidence['gates'].get('P0')=='PASS' or evidence['gates'].get('healthy_after_kills')=='PASS':
        parent=evidence['topology']['parent']
        assert all(e['parent']==parent for e in events if e['kind']=='child_started')
        clients={e['pid'] for e in events if e['kind']=='client_created'}
        assert all(e['pid'] in clients for e in events if e['kind']=='claim')
        result['client_owner_pids']=sorted(clients)
    if evidence['gates'].get('transcript_claim4')=='PASS':
        from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process
        durable=Run(directory)
        journal=durable.events()
        assert not any(e.get('event')=='torn_record' for e in journal)
        assert all(v=='VALID' for v in evidence['retained_prior']['retained'].values())
        killed={k['pid'] for k in kills}
        for case,stage,budget in [('poison_transcript','transcript',4),('poison_prep','learning_preparation',3)]:
            claims=[e for e in events if e['kind']=='claim' and e.get('case')==case and e.get('stage')==stage]
            hangs=[e for e in events if e['kind']=='hang' and e.get('case')==case]
            assert len(claims)==len(hangs)==budget
            assert all(e['pid'] in killed for e in hangs), 'Missing actual SIGKILL evidence'
            assert [e['epoch'] for e in claims]==list(range(1,budget+1))
            assert len({e['token_fingerprint'] for e in claims})==budget
            assert len({e['intent_id'] for e in claims})==len({e['generation'] for e in claims})==1
            result[case+'_timeline']=[{'at':e['at'],'pid':e['pid'],'epoch':e['epoch'],
                'intent_id':e['intent_id'],'generation':e['generation'],'token_fingerprint':e['token_fingerprint']} for e in claims]
            final=evidence['audit_before_cleanup'][case]
            terminal=evidence['snapshots']['terminal'][case]
            for field in ['processing_status','learning_status','processing_retryable','learning_retryable','intents','object_ids']:
                assert final[field]==terminal[field], 'Terminal product/state changed'
        cycles=[e for e in journal if e.get('event')=='checkpoint' and e.get('scenario_id','').startswith('no-resurrection-')]
        assert len(cycles)==2
        assert all(len([e for e in journal if e.get('event')=='child_termination_replacement' and e.get('scenario_id')==case])==budget
            for case,budget in [('poison_transcript',4),('poison_prep',3)])
        assert not any(same_process(e['identity']) for e in durable.resources('process') if e.get('identity'))
        result['durable_journal']={'run_id':durable.manifest['run_id'],'records':len(journal),'torn':0,'no_resurrection_cycles':2}
    if evidence['gates'].get('P2')=='PASS':
        killed={k['pid'] for k in kills}
        assert all(e['pid'] in killed for e in events if e['kind']=='hang')
        reserved={r['id'] for r in evidence['starvation_reserved']}
        assert all(any(e['kind']=='task_finished' and e.get('task_id')==r for e in events) for r in reserved)
        claims=defaultdict(list)
        for e in events:
            if e['kind']=='claim': claims[e['intent_id']].append(e)
        for values in claims.values():
            assert len({e['token_fingerprint'] for e in values})==len(values)
            assert [e['epoch'] for e in values]==list(range(1,len(values)+1))
            assert len({e['generation'] for e in values})==1
        result['starved_receipts_executed']=sorted(reserved)
    def rows(name): return db.schema('v3').table(name).select('*').execute().data or []
    videos=rows('videos'); intents=rows('video_work_intents')
    assert not [v for v in videos if v.get('metadata',{}).get('fixture_run')==evidence['nonce']]
    assert not intents, 'Unexpected residual intent: STOP'
    users=db.auth.admin.list_users()
    assert not [u for u in users if u.email==f'deeplingo.v6b2f.{evidence["nonce"]}@example.invalid']
    fingerprints={}
    for name in ['videos','video_transcripts','transcript_segments','concepts','learning_objects','session_activities']:
        fingerprints[name]=hashlib.sha256(json.dumps(sorted(rows(name),key=lambda r:r['id']),sort_keys=True).encode()).hexdigest()
    assert fingerprints==evidence['fingerprints_before']
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=2,socket_connect_timeout=2,retry_on_timeout=False)
    queued=sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list')
    assert queued==broker.hlen('unacked')==broker.zcard('unacked_index')==0
    broker.close()
    actors=[p['pid'] for p in evidence['processes']]+[e['pid'] for e in events if e['kind']=='child_started']
    if directory.parent==PRIVATE:
        from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process
        owned=Run(directory).resources('process')
        assert not any(same_process(e['identity']) for e in owned if e.get('identity'))
    else:
        assert not any(Path(f'/proc/{pid}').exists() for pid in actors)
    inspected=celery_app.control.inspect(timeout=2)
    assert not any([inspected.active(),inspected.reserved(),inspected.scheduled()])
    result['cleanup']={'db_fixture_residue':0,'auth_fixture_residue':0,'work_intents':0,'retry_due':0,
                       'queued':0,'reserved':0,'unacked':0,'owned_actors_remaining':0,
                       'shared_fingerprints_unchanged':True,'fingerprints':fingerprints}
    args.output.write_text(json.dumps(result,indent=2))
    print(json.dumps({'independent_audit':'PASS','kills':len(kills),'cleanup':result['cleanup']}))


if __name__=='__main__': main()
