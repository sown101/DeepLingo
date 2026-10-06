"""Offline evidence index for the stopped targeted run. No hosting or repairs."""
import json
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.plan_phase2_resume_v6b2fh import build_plan, PASS
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run


def main():
    plan=build_plan()
    evidence=json.loads((proof.FOLDER/'phase2-targeted-live-v6b2f.json').read_text())
    audit=json.loads((proof.FOLDER/'phase2-targeted-cleanup-audit-v6b2f.json').read_text())
    assert evidence['verdict']=='BLOCKED' and audit['cleanup_audit']=='PASS'
    assert evidence['run_id']==audit['run_id']
    assert evidence['source_sha256']==proof.source_hash()
    run=Run(evidence['runtime_directory']);journal=run.events()
    assert not any(e.get('event')=='torn_record' for e in journal)
    assert set(evidence['gates'])=={'F11'}
    assert any(e.get('event')=='checkpoint' and e.get('scenario_id')=='F11' and
        e.get('status')=='RECOVERY_VERIFIED' for e in journal)
    details=evidence['gates']['F11']['details']
    assert details['failed_send_consumed_no_claim'] and details['no_manual_enqueue']
    assert details['completed_epoch']==2 and details['same_generation']==1
    scenarios={}
    for key,value in plan['scenarios'].items():
        scenarios[key]={'status':'RETAINED PASS' if value['classification']==PASS else 'BLOCKED / INCOMPLETE',
            'provenance':value}
    scenarios['F11']={'status':'NEW HOSTED PASS','run_id':evidence['run_id'],
        'artifact':'phase2-targeted-live-v6b2f.json:gates.F11','details':details}
    # Dependent invariants require the new complete matrix, not successful cleanup.
    scenarios['I4']['status']='BLOCKED / FINAL AUDIT INCOMPLETE'
    result={'verdict':'6B-2F BLOCKED — qualification journal defect',
        'async_reliability':'NOT COMPLETE','project_ref':evidence['project_ref'],
        'run_id':evidence['run_id'],'source_sha256':evidence['source_sha256'],
        'retained_input_sha256':plan['input_sha256'],'scenarios':scenarios,
        'production_changes':'NONE','migration':'NONE','cleanup':'PASS',
        'remaining_F':[k for k in plan['remaining_F'] if k!='F11'],
        'remaining_S':['S04'],'remaining_C':['C3','C4'],'final_audit':[f'I{i}' for i in range(1,11)]}
    (proof.FOLDER/'phase2-targeted-evidence-index-v6b2f.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({'verdict':result['verdict'],'new_hosted_pass':['F11'],'remaining_F':result['remaining_F']}))


if __name__=='__main__':main()
