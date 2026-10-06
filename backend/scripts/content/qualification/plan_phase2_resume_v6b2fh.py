"""Offline-only evidence retention and targeted authorization plan. No live APIs."""
import argparse
import hashlib
import json
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.audit_phase2_v6b2f import retained
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, PRIVATE

PASS='PASS — evidence retained'


def build_plan():
    folder=proof.FOLDER
    load=lambda name:json.loads((folder/name).read_text())
    previous=load('phase2-live-v6b2f.json')
    assert previous['run_id']=='ae8b0b87-7ed0-483a-bb1d-44defce7b9c0'
    assert previous['verdict']=='BLOCKED' and previous['project_ref']=='sqlcckgdfxyrepqawahn'
    run=Run(PRIVATE/previous['run_id']);journal=run.events()
    assert not any(e.get('event')=='torn_record' for e in journal)
    config=json.loads((run.directory/'fixture.json').read_text())
    exact_bundle_matches=config['source_sha256']==proof.hosted.source_hash()
    if not exact_bundle_matches:
        from scripts.content.qualification.analyze_journal_v6b2fh2 import business_hashes
        anchor=load('phase2-h2-growth-baseline.json')
        assert anchor['pre_h2_qualified_bundle']==config['source_sha256']
        assert anchor['pre_h2_business_hashes']==business_hashes(), 'Business/worker topology source drift'
        assert anchor['immutable_artifacts']['phase2-live-v6b2f.json']==hashlib.sha256((folder/'phase2-live-v6b2f.json').read_bytes()).hexdigest()
    assert config['phase2_sha256']==previous['source_sha256']
    audit=load('phase2-cleanup-audit-v6b2f.json')
    assert audit['run_id']==previous['run_id'] and audit['cleanup_audit']=='PASS'
    assert all(audit[k]==0 for k in ['db','auth','queued','reserved','unacked','retry_due','owned_processes'])
    assert audit['shared_fingerprints_unchanged']
    confirmed={e['scenario_id'] for e in journal if e.get('event')=='checkpoint' and e.get('status')=='RECOVERY_VERIFIED'}
    expected={'F01','F02','F07','F08','F09','F10','S01','S02','S03','S05'}
    assert set(previous['gates'])==expected and confirmed>=expected
    table={}
    for key in sorted(expected):
        assert previous['gates'][key]['status']=='PASS'
        table[key]={'classification':PASS,'evidence':'phase2-live-v6b2f.json:gates.'+key,
            'run_id':previous['run_id'],'reason':'Completed RECOVERY_VERIFIED checkpoint plus persistence; global F11 failure/cleanup does not invalidate it.'}
    for key,value in retained().items():
        table[key]={'classification':PASS,'evidence':value['evidence_artifact'],
            'evidence_round':value['actual_evidence_round'],'reason':value['reason']}
    for key in ['F03','F04','F05','F06','F13','F14','F16','S04']:
        table[key]={'classification':'NOT RUN','reason':'Planned fresh combined group was not reached; prior baseline closure is not reopened.'}
    table['F11']={'classification':'INVALIDATED BY HARNESS BUG','needs_targeted_rerun':True,
        'reason':'Only the Beat-specific expected marker/checkpoint is invalid. Actual old Worker loss/epoch2 completion observations remain partial evidence, not a completed corrected gate.'}
    table['F15']={'classification':'PARTIAL','evidence':'remaining-b205-independent-audit.json',
        'reason':'Hanging/healthy prefork component retained; fresh terminal-class plus healthy group not run.'}
    table['F24']={'classification':'PARTIAL','evidence':'activity-materialization-supplement-v6b2d.json',
        'reason':'Hosted CAS role denial/current saved catalog retained; new work-field live probes not run.'}
    combined={'C1':['F01','F02'],'C2':['F09','F10','S03'],'C3':['F16','S04'],
        'C4':['F07','F05','F06','F16'],'C5':['F12'],'C6':['F20']}
    for key,dependencies in combined.items():
        status=PASS if key in {'C1','C2','C5','C6'} else 'NOT RUN' if key=='C3' else 'PARTIAL'
        table[key]={'classification':status,'dependencies':dependencies,
            'reason':'Exact interaction retained' if status==PASS else 'Needs actual retry recovery / duplicate-after-recovery plus fencing, not ordinary duplicate delivery.'}
    invariants={'I1':['F01','F02','S05'],'I2':['F03','F04','F16','S04'],'I3':['F05','F06'],
        'I4':['F12','F16'],'I5':['F12','F13','F14'],'I6':['F23'],'I7':['F07','F08'],
        'I8':['F19','F20','F21','F22'],'I9':['F24'],'I10':['S01','S02','S03','S04','S05']}
    for key,dependencies in invariants.items():
        table[key]={'classification':PASS if key in {'I1','I6','I7','I8'} else 'PARTIAL',
            'dependencies':dependencies,'reason':'Final cross-run audit required; partial dependencies cannot be promoted to PASS.'}
    assert set(table)=={f'F{i:02}' for i in range(1,25)}|{f'S{i:02}' for i in range(1,6)}|{f'C{i}' for i in range(1,7)}|{f'I{i}' for i in range(1,11)}
    paths=[folder/'phase2-live-v6b2f.json',folder/'phase2-report-v6b2f.md',folder/'phase2-cleanup-audit-v6b2f.json',run.directory/'journal.jsonl']
    return {'verdict':'READY TO RESUME 6B-2F PHASE 2 HOSTED CERTIFICATION — AUTHORIZATION REQUIRED',
        'hosted_execution_this_task':'NONE','production_changes':'NONE','previous_run_id':previous['run_id'],
        'previous_source_aggregate':previous['source_sha256'],'current_harness_aggregate':proof.source_hash(),
        'original_production_bundle_matches':exact_bundle_matches,'business_bundle_matches':True,
        'certification_runtime_changed':not exact_bundle_matches,'journal_records':len(journal),
        'input_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},'scenarios':table,
        'remaining_F':['F11','F13','F14','F15','F03','F04','F16','F05','F06','F24'],
        'remaining_S':['S04'],'remaining_C':['C3','C4'],'final_audit':[f'I{i}' for i in range(1,11)],
        'resume_order':['Fresh guarded preflight/source/topology/ownership, no DDL',
            'F11 corrected due retry loss; future retry, ARM/TRIGGER/DB snapshot/RELEASE, automatic completion',
            'F13/F14/F15 plus preparation-transient fixture needed by later preparation stale replay',
            'F03 separate immediate-after-claim window; do NOT relabel F04 as F03',
            'F04/F16/S04 retry execution child death, processing snapshot, natural lease recovery; C3',
            'F05/F06 both-stage stale success/failure business-hash denial; duplicate after recovery receipt; C4',
            'F24 hosted work-field/RPC role attacks; retain unchanged CAS component',
            'Cross-run matrix/C1–C6/I1–I10 persistence audit before deletion',
            'Manifest-only cleanup, independent residue/fingerprint/owned-process audit',
            'Focused and full backend regression; conditional final closure only if all PASS'],
        'guardrails':['Separate explicit hosted authorization required; do not run original all-gates outer command',
            'New run-owned fixtures because old ones were cleaned; never reconstruct them under old UUIDs',
            'Keep old evidence immutable; new run/source hash and references, no old claims of fresh verification',
            'Stop on correctness violation; no production hot-fix, SQL migration, shared purge or unrelated kill',
            'On interruption inspect journal AND authoritative DB; resume only owned checkpoint or cleanup affected fixture']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-only',action='store_true',required=True)
    parser.parse_args()
    plan=build_plan()
    (proof.FOLDER/'phase2-h-resume-plan-v6b2fh.json').write_text(json.dumps(plan,indent=2))
    print(json.dumps({'verdict':plan['verdict'],'scenarios':len(plan['scenarios']),
        'remaining_F':plan['remaining_F'],'hosted_execution':'NONE'}))


if __name__=='__main__':main()
