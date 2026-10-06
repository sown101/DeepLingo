"""Read-only cleanup audit of a stopped Phase2 run; never certifies its matrix."""
import json
from pathlib import Path
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--targeted',action='store_true')
    args=parser.parse_args()
    proof.hosted.guard(True)
    artifact=proof.TARGETED_ARTIFACT if args.targeted else 'phase2-live-v6b2f.json'
    evidence=json.loads((proof.FOLDER/artifact).read_text())
    assert evidence['verdict']=='BLOCKED', 'This audit is for a stopped, incomplete run'
    assert evidence['source_sha256']==proof.source_hash()
    run=Run(Path(evidence['runtime_directory']))
    config=json.loads((run.directory/'fixture.json').read_text())
    journal=run.events()
    assert not any(e.get('event')=='torn_record' for e in journal)
    assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
    from app.platform.supabase import supabase_service as db
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from redis import Redis
    def rows(name):return db.schema('v3').table(name).select('*').execute().data or []
    ids={v['id'] for v in config['videos'].values()}
    assert not any(r['id'] in ids for r in rows('videos'))
    assert not any(r['video_id'] in ids for r in rows('learner_videos'))
    assert not rows('video_work_intents')
    assert not any(str(u.id)==config['user_id'] for u in db.auth.admin.list_users())
    fingerprints={name:proof.digest(sorted(rows(name),key=lambda r:r['id'])) for name in evidence['fingerprints_before']}
    cleanup=json.loads((proof.FOLDER/'phase2-h2-resume-stopped-cleanup-v6b2f.json').read_text()) if args.targeted else evidence['cleanup']
    if args.targeted:
        assert cleanup['run_id']==evidence['run_id'] and cleanup['cleanup_audit']=='PASS'
    assert fingerprints==evidence['fingerprints_before']==cleanup['fingerprints_after']
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    try:
        assert broker.ping()
        assert sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list')==0
        assert broker.hlen('unacked')==broker.zcard('unacked_index')==0
    finally:broker.close()
    inspect=celery_app.control.inspect(timeout=2)
    assert not any([inspect.active(),inspect.reserved(),inspect.scheduled()])
    result={'run_id':evidence['run_id'],'project_ref':config['project_ref'],
        'cleanup_audit':'PASS','certification':'BLOCKED — MATRIX INCOMPLETE',
        'db':0,'auth':0,'queued':0,'reserved':0,'unacked':0,'retry_due':0,'owned_processes':0,
        'shared_fingerprints_unchanged':True,'durable_journal_records':len(journal),
        'matrix_gates_completed':sorted(evidence['gates']),
        'fixture_broker_before_cleanup':(cleanup if args.targeted else evidence)['audit_before_cleanup']['broker']}
    output='phase2-h2-resume-cleanup-audit-v6b2f.json' if args.targeted else 'phase2-cleanup-audit-v6b2f.json'
    (proof.FOLDER/output).write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='fixture_broker_before_cleanup'}))


if __name__=='__main__':main()
