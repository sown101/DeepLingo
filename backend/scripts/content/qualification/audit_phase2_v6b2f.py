"""Read-only independent Phase2 evidence, reuse and cleanup audit. Never repairs state."""
import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process


def retained():
    folder=proof.FOLDER
    load=lambda name:json.loads((folder/name).read_text())
    prior=load('content-retry-remaining-live-v6b2er.json')
    prior_audit=load('retry-evidence-audit-v6b2er.json')
    phase1=load('remaining-b205-hosted-live.json')
    phase1_audit=load('remaining-b205-independent-audit.json')
    cas=load('activity-materialization-live-core-v6b2d.json')
    cas_security=load('activity-materialization-supplement-v6b2d.json')
    catalog=load('phase2-catalog-preflight-v6b2f.json')
    baseline=load('async-certification-preflight-v6b2f.json')
    for name,value in catalog['function_md5'].items():
        if name in baseline['rpc_definition_md5']:assert value==baseline['rpc_definition_md5'][name]
    assert prior['verdict']==prior_audit['verdict']=='PASS'
    assert prior['gates']['admission_cap']['maximum_active']==50
    assert sorted(r['status'] for r in prior['gates']['admission_cap']['results'])==[202,503]
    assert prior['gates']['admission_cap']['rejected_partial_rows']==0
    assert prior['gates']['admission_cap']['terminal_releases_capacity']
    assert prior['gates']['authorized_fresh_generation_history'] and prior_audit['original_failed_history_unchanged']
    assert phase1['gates']['transcript_claim4']==phase1['gates']['preparation_claim3']=='PASS'
    assert phase1_audit['durable_journal']['no_resurrection_cycles']==2
    assert len(phase1_audit['actual_hard_kills'])==7 and phase1['gates']['healthy_after_kills']=='PASS'
    assert cas['verdict']=='CORE HTTP/PROCESS GATES PASS; supplementary security/Practice/Review gates still required'
    assert cas_security['verdict']=='PASS'
    assert all(cas['gates'][k]['pass'] for k in ['different','before','after'])
    assert cas['gates']['different']['candidate_x_hash']!=cas['gates']['different']['candidate_y_hash']
    assert sorted(cas['gates']['different']['request_statuses'])==['persisted','reused']
    assert cas['gates']['before']['request_statuses']==['receipt_lost','persisted']
    assert cas['gates']['after']['request_statuses']==['receipt_lost','reused']
    assert cas_security['gates']['anon_db_write_denied']['rpc_code']=='42501'
    assert cas_security['gates']['authenticated_db_write_denied']['table_code']=='42501'
    reasons={
        'F12':('remaining-b205-independent-audit.json','6B-2F Phase1','Same PostgreSQL claim budget/recovery/failure policy; actual prefork4/3 plus typed2E exhaustion; two completed exclusion cycles.'),
        'F17':('content-retry-remaining-live-v6b2er.json','6B-2E-R','Consumer-quiesced actual49/race202/503/max50/loser0; admission SQL hash unchanged; no pool dependency.'),
        'F18':('content-retry-remaining-live-v6b2er.json','6B-2E-R','Actual current-owner terminal release plus new accepted admission; same cap SQL, no pool dependency.'),
        'F19':('activity-materialization-live-core-v6b2d.json','6B-2D','Actual X/Y PostgreSQL race converged; CAS fingerprint/API path unchanged; Celery not involved.'),
        'F20':('activity-materialization-live-core-v6b2d.json','6B-2D','Actual committed CAS/API exit72 loses receipt; fresh authenticated HTTP retry reuses winner; no pool dependency.'),
        'F21':('activity-materialization-live-core-v6b2d.json','6B-2D','Actual API exit71 before CAS, absence and new process persist; no pool dependency.'),
        'F22':('activity-materialization-live-core-v6b2d.json','6B-2D','Actual API exit72 after CAS; canonical persisted and new process reuses; no pool dependency.'),
        'F23':('content-retry-remaining-live-v6b2er.json','6B-2E-R','Owner/nonowner authenticated retry new UUID/gen, failed history identical; unchanged admission authority; completion requalified separately.')}
    return {key:{'status':'PASS — RETAINED EQUIVALENT','evidence_artifact':file,'actual_evidence_round':round,'reason':reason}
        for key,(file,round,reason) in reasons.items()}


def targeted_matrix(evidence):
    """Audit immutable retained evidence plus this run, without touching hosting."""
    from scripts.content.qualification.plan_phase2_resume_v6b2fh2 import build_h2_plan
    plan=build_h2_plan()
    index={key:{'status':value['classification'],**value} for key,value in plan['scenarios'].items()
        if value['classification'] in {'RETAINED PASS','NEW HOSTED PASS'} and key.startswith(('F','S'))}
    expected=set(plan['remaining_F']+plan['remaining_S'])
    assert set(evidence['gates'])==expected
    for key,value in evidence['gates'].items():
        assert value['status']=='PASS'
        index[key]={'status':'NEW HOSTED PASS','evidence_artifact':proof.TARGETED_ARTIFACT,
            'run_id':evidence['run_id'],'details':value['details']}
    assert set(index)=={f'F{i:02}' for i in range(1,25)}|{f'S{i:02}' for i in range(1,6)}
    combined={'C1':['F01','F02'],'C2':['F09','F10','S03'],'C3':['F16','S04'],
        'C4':['F07','F05','F06','F16'],'C5':['F12','F15'],'C6':['F20']}
    invariants={'I1':['F01','F02','S05'],'I2':['F03','F04','F16','S04'],
        'I3':['F05','F06'],'I4':['F12','F16'],'I5':['F12','F13','F14','F15'],
        'I6':['F23'],'I7':['F07','F08'],'I8':['F19','F20','F21','F22'],
        'I9':['F24'],'I10':['S01','S02','S03','S04','S05']}
    for deps in list(combined.values())+list(invariants.values()):
        assert all(index[key]['status'] in {'RETAINED PASS','NEW HOSTED PASS'} for key in deps)
    return {'scenarios':index,'combined':combined,'invariants':invariants,
        'retained_input_sha256':plan['retained_input_sha256']}


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--targeted',action='store_true')
    args=parser.parse_args()
    proof.hosted.guard(True)
    artifact=proof.TARGETED_ARTIFACT if args.targeted else 'phase2-live-v6b2f.json'
    evidence=json.loads((proof.FOLDER/artifact).read_text())
    assert evidence['verdict']=='LIVE GROUPS PASS — FINAL AUDIT/REGRESSION PENDING'
    assert evidence['source_sha256']==proof.source_hash()
    run=Run(Path(evidence['runtime_directory']));journal=run.events()
    assert not any(e.get('event')=='torn_record' for e in journal)
    assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
    assert evidence['cleanup']['shared_unchanged'] and all(evidence['cleanup'][k]==0 for k in ['db','auth','queued','unacked','retry_due'])
    index=targeted_matrix(evidence)['scenarios'] if args.targeted else retained()
    if not args.targeted:
        for id,value in evidence['gates'].items():
            assert value['status']=='PASS'
            index[id]={'status':'PASS — FRESH','evidence_artifact':artifact,'actual_evidence_round':'6B-2F Phase2','details':value['details']}
    assert set(index)=={f'F{i:02}' for i in range(1,25)}|{f'S{i:02}' for i in range(1,6)}
    events=evidence['events'];claims=defaultdict(list)
    for e in events:
        if e['kind']=='claim':claims[e['intent_id']].append(e)
    for values in claims.values():
        assert [e['epoch'] for e in values]==list(range(1,len(values)+1))
        assert len({e['token_fingerprint'] for e in values})==len(values)
        assert len({e['generation'] for e in values})==1
    audits=evidence['audit_before_cleanup']
    for case,snapshot in audits.items():
        assert len({(r['stage'],r['generation']) for r in snapshot['intents']})==len(snapshot['intents'])
        assert all('claim_token' not in r for r in snapshot['intents'])
        if snapshot['learning_status']=='ready':assert len(snapshot['object_ids'])==1
    death=next(r for r in audits['death']['intents'] if r['stage']=='transcript')
    assert death['claim_epoch']==3 and death['recovery_count']==1
    # A duplicate AFTER canonical recovery must really execute and fail to claim.
    duplicate=[e for e in events if e['kind']=='task_finished' and isinstance(e.get('result'),dict)
        and e['result'].get('work_intent_id')==death['id'] and e['result'].get('status')=='not_claimed']
    assert duplicate, 'Missing post-recovery duplicate execution receipt'
    assert any(e.get('event')=='owned_child_sigkill' for e in journal)
    from app.platform.supabase import supabase_service as db
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from redis import Redis
    def rows(name):return db.schema('v3').table(name).select('*').execute().data or []
    config=json.loads((run.directory/'fixture.json').read_text());ids={v['id'] for v in config['videos'].values()}
    assert not [r for r in rows('videos') if r['id'] in ids]
    assert not rows('video_work_intents')
    assert not any(str(u.id)==config['user_id'] for u in db.auth.admin.list_users())
    fingerprints={name:proof.digest(sorted(rows(name),key=lambda r:r['id'])) for name in evidence['fingerprints_before']}
    assert fingerprints==evidence['fingerprints_before']
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    try:
        assert broker.ping()
        assert sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list')==broker.hlen('unacked')==broker.zcard('unacked_index')==0
    finally:broker.close()
    inspect=celery_app.control.inspect(timeout=2)
    assert not any([inspect.active(),inspect.reserved(),inspect.scheduled()])
    combined={'C1':['F01','F02'],'C2':['F09','F10','S03'],'C3':['F16','S04'],
              'C4':['F07','F05','F06','F16'],'C5':['F12','F15'],'C6':['F20']}
    invariants={'I1':['F01','F02','S05'],'I2':['F03','F04','S02','S04'],'I3':['F05','F06'],
        'I4':['F12','F16'],'I5':['F12','F13','F14'],'I6':['F23'],'I7':['F07','F08'],
        'I8':['F19','F20','F21','F22'],'I9':['F24'],'I10':['S01','S02','S03','S04','S05']}
    result={'round':'6B-2F Phase2','project_ref':config['project_ref'],'run_id':run.manifest['run_id'],
        'independent_audit':'PASS — REGRESSION STILL REQUIRED','scenarios':index,'combined':combined,'invariants':invariants,
        'post_recovery_duplicate_task_ids':[e['task_id'] for e in duplicate],
        'durable_journal_records':len(journal),'cleanup':{'db':0,'auth':0,'queued':0,'reserved':0,'unacked':0,'retry_due':0,
        'owned_processes':0,'shared_fingerprints_unchanged':True},'topology':evidence['topology']}
    if args.targeted:
        matrix=targeted_matrix(evidence)
        assert evidence['pre_cleanup_matrix']==matrix
        result.update(matrix)
    output='phase2-targeted-independent-audit-v6b2f.json' if args.targeted else 'phase2-independent-audit-v6b2f.json'
    (proof.FOLDER/output).write_text(json.dumps(result,indent=2))
    print(json.dumps({'audit':'PASS','matrix':len(index),'combined':len(combined),'invariants':len(invariants),'cleanup':result['cleanup']}))


if __name__=='__main__':main()
