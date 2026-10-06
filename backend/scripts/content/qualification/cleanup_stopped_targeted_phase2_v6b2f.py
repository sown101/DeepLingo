"""Authorized manifest-only cleanup after journal exhaustion; never resumes gates."""
import argparse
import hashlib
import json
from pathlib import Path
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorized-development-cleanup',action='store_true',required=True)
    parser.add_argument('--run',type=Path,required=True)
    args=parser.parse_args()
    run=Run(args.run)
    assert run.manifest['scope']=='authorized-development'
    config=json.loads((run.directory/'fixture.json').read_text())
    assert config['targeted'] is True
    proof.hosted.guard(True,config)
    evidence=json.loads((proof.FOLDER/proof.TARGETED_ARTIFACT).read_text())
    assert evidence['run_id']==run.manifest['run_id'] and evidence['source_sha256']==proof.source_hash()
    journal=run.events()
    assert not any(e.get('event')=='torn_record' for e in journal)
    assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
    from app.platform.supabase import supabase_service as db
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from redis import Redis
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    base.RUN,base.DIRECTORY,base.ROLE=config,run.directory,'cleanup'
    def rows(name,**filters):
        query=db.schema('v3').table(name).select('*')
        for key,value in filters.items():query=query.eq(key,str(value))
        return query.execute().data or []
    result={'run_id':run.manifest['run_id'],'project_ref':config['project_ref'],
        'certification':'BLOCKED — journal budget exhaustion; no production violation established',
        'cleanup_audit':'IN PROGRESS','source_sha256':evidence['source_sha256'],
        'journal_sha256':hashlib.sha256((run.directory/'journal.jsonl').read_bytes()).hexdigest(),
        'journal_bytes':(run.directory/'journal.jsonl').stat().st_size,'journal_records':len(journal),
        'gates_completed':sorted(evidence['gates']),
        'audit_before_cleanup':{case:base.snapshot(case) for case in config['videos']},
        'cleanup_scope':'manifest-owned only; no queue purge or shared content deletion'}
    output=proof.FOLDER/'phase2-h2-resume-stopped-cleanup-v6b2f.json'
    def save():output.write_text(json.dumps(result,indent=2))
    save()
    concepts=set()
    for v in config['videos'].values():
        videos=rows('videos',id=v['id'])
        if not videos:continue
        assert videos[0]['metadata'].get('fixture_run')==config['nonce']
        assert all(r['user_id']==config['user_id'] for r in rows('learner_videos',video_id=v['id']))
        objects=rows('learning_objects',video_id=v['id'])
        assert not any(rows('session_activities',learning_object_id=r['id']) for r in objects)
        concepts.update(r['concept_id'] for r in objects)
        db.schema('v3').table('learning_objects').delete().eq('video_id',v['id']).execute()
        db.schema('v3').table('videos').delete().eq('id',v['id']).execute()
    for id in concepts:
        assert not rows('learning_objects',concept_id=id)
        assert rows('concepts',id=id)[0]['normalized_text']==config['word']
        db.schema('v3').table('concepts').delete().eq('id',id).execute()
    user=db.auth.admin.get_user_by_id(config['user_id']).user
    assert user.email==f"deeplingo.phase2.{config['nonce']}@example.invalid"
    db.auth.admin.delete_user(config['user_id'])
    events=base.events()
    owned={e['task_id'] for e in events if e.get('kind') in {'published','beat_published','task_started'} and e.get('task_id')}
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    try:
        assert broker.ping()
        removed=[]
        for key in broker.scan_iter():
            if broker.type(key)!=b'list':continue
            assert broker.llen(key)<=1000
            for raw in broker.lrange(key,0,999):
                parsed=message(raw)
                if parsed['id'] in owned:
                    broker.lrem(key,1,raw);removed.append(parsed['id'])
        for tag,raw in broker.hgetall('unacked').items():
            envelope,_,_=json.loads(raw)
            if envelope.get('headers',{}).get('id') in owned:
                assert broker.hget('unacked',tag)==raw
                broker.hdel('unacked',tag);broker.zrem('unacked_index',tag)
        counts={'queued':sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list'),
            'unacked':broker.hlen('unacked'),'unacked_index':broker.zcard('unacked_index')}
        result['removed_owned_receipts']=removed
        result['broker']=counts;save()
        assert all(v==0 for v in counts.values()), 'Unowned broker residue: never purge'
    finally:broker.close()
    control=celery_app.control.inspect(timeout=2)
    assert not any([control.active(),control.reserved(),control.scheduled(),control.ping()])
    fingerprints={name:proof.digest(sorted(rows(name),key=lambda r:r['id'])) for name in evidence['fingerprints_before']}
    assert fingerprints==evidence['fingerprints_before']
    assert not any(rows('videos',id=v['id']) or rows('video_work_intents',video_id=v['id']) or
        rows('learner_videos',video_id=v['id']) for v in config['videos'].values())
    assert not rows('video_work_intents')
    assert not any(str(u.id)==config['user_id'] for u in db.auth.admin.list_users())
    assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
    result.update(cleanup_audit='PASS',db=0,auth=0,queued=0,reserved=0,unacked=0,retry_due=0,
        owned_processes=0,shared_fingerprints_unchanged=True,fingerprints_after=fingerprints)
    save()
    print(json.dumps({k:result[k] for k in ['run_id','cleanup_audit','gates_completed','db','auth','queued',
        'reserved','unacked','retry_due','owned_processes','shared_fingerprints_unchanged']}))


if __name__=='__main__':main()
