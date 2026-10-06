"""Offline H2 retention/remaining matrix. No vendor clients or hosted execution."""
import hashlib
import json
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.plan_phase2_resume_v6b2fh import build_plan, PASS
from scripts.content.qualification.analyze_journal_v6b2fh2 import business_hashes
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run


def build_h2_plan():
    old=build_plan();folder=proof.FOLDER
    anchor=json.loads((folder/'phase2-h2-growth-baseline.json').read_text())
    for name,digest in anchor['immutable_artifacts'].items():
        assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==digest, 'Retained artifact changed'
    assert business_hashes()==anchor['pre_h2_business_hashes']
    evidence=json.loads((folder/'phase2-targeted-live-v6b2f.json').read_text())
    run=Run(evidence['runtime_directory']);raw=(run.directory/'journal.jsonl').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==anchor['journal_sha256']
    journal=run.events();assert not any(e.get('event')=='torn_record' for e in journal)
    checkpoint=next(e for e in journal if e.get('event')=='checkpoint' and
        e.get('scenario_id')=='F11' and e.get('status')=='RECOVERY_VERIFIED')
    assert set(evidence['gates'])=={'F11'} and evidence['gates']['F11']['status']=='PASS'
    intent=evidence['gates']['F11']['details']['same_uuid']
    required=['FAULT_ARMED','FAULT_TRIGGERED','INTENT_PUBLICATION_FAILED','FAULT_RELEASED','INTENT_PUBLICATION_SUCCEEDED']
    events=[next(e for e in journal if e.get('event')==kind and e.get('intent_uuid')==intent) for kind in required]
    assert [e['timestamp'] for e in events]==sorted(e['timestamp'] for e in events)
    assert events[-1]['timestamp']<checkpoint['timestamp']
    audit=json.loads((folder/'phase2-targeted-stopped-cleanup-v6b2f.json').read_text())
    state=audit['audit_before_cleanup']['broker']
    assert state['learning_status']=='ready' and len(state['object_ids'])==1
    transcript=next(r for r in state['intents'] if r['stage']=='transcript')
    assert transcript['id']==intent and transcript['generation']==1 and transcript['claim_epoch']==2 and transcript['state']=='completed'
    table={}
    for key,value in old['scenarios'].items():
        status='RETAINED PASS' if value['classification']==PASS else 'PARTIAL' if value['classification']=='PARTIAL' else 'NOT RUN'
        table[key]={'classification':status,'provenance':value}
    table['F11']={'classification':'NEW HOSTED PASS','run_id':evidence['run_id'],
        'evidence':'phase2-targeted-live-v6b2f.json:gates.F11','journal_sha256':anchor['journal_sha256'],
        'checkpoint_at':checkpoint['timestamp'],'reason':'Complete durably persisted sequence and canonical state before overflow.'}
    for key in ['F13','F14','F15']:table[key]['classification']='PARTIAL'
    remaining=[key for key,value in table.items() if value['classification'] in {'NOT RUN','PARTIAL','INVALIDATED'}]
    return {'verdict':'READY TO RESUME TARGETED 6B-2F PHASE 2 HOSTED CERTIFICATION',
        'hosted_execution_this_task':'NONE','production_changes':'NONE','migration':'NONE',
        'business_bundle_matches':True,'certification_runtime_changed':True,
        'current_harness_aggregate':proof.source_hash(),'scenarios':table,
        'remaining_F':[key for key in remaining if key.startswith('F')],
        'remaining_S':[key for key in remaining if key.startswith('S')],
        'remaining_C':[key for key in remaining if key.startswith('C')],
        'final_invariant_audit':[f'I{i}' for i in range(1,11)],
        'f11_integrity':'PASS — NOT REEXECUTED','retained_input_sha256':anchor['immutable_artifacts'],
        'status':'6B-2F BLOCKED pending hosted resume; Async Reliability NOT COMPLETE',
        'next':'Request authorization for only remaining hosted gates. No automatic hosting.'}


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-only',action='store_true',required=True);parser.parse_args()
    result=build_h2_plan()
    (proof.FOLDER/'phase2-h2-resume-plan.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ['verdict','f11_integrity','remaining_F','remaining_S','remaining_C']}))


if __name__=='__main__':main()
