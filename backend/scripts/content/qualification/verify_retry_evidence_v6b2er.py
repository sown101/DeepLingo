"""Offline audit of redacted real-process evidence; no fabricated live results."""
import json
from scripts.content.qualification.diagnose_broker_v6b2er import ROOT


def main():
    folder=ROOT/'docs/architecture/backend'
    proof=json.loads((folder/'content-retry-remaining-live-v6b2er.json').read_text())
    prior=json.loads((folder/'content-retry-live-v6b2e.json').read_text())
    duplicate=json.loads((folder/'content-retry-not-due-v6b2e.json').read_text())
    broker=json.loads((folder/'remaining-broker-cleanup-v6b2er.json').read_text())
    assert proof['verdict']=='PASS' and proof['cleanup']['db_residue']==0
    assert prior['audits']['resumed_retry']['learning_status']=='ready'
    assert duplicate['verdict']=='PASS' and duplicate['run']==proof['run']
    assert broker['verified'] and broker['test_queued']==broker['test_unacked']==0
    allowed={'transient_timeout','transient_network','provider_rate_limit','provider_temporary','database_temporary',
             'content_unavailable','validation_failed','invariant_violation','configuration_error','unknown_failure','lease_lost','retry_exhausted'}
    rows=[row for case in proof['audit_before_cleanup'].values() for row in case['intents']]
    rows+= [row for case in proof['audits']['cap'] for row in case['intents']]
    assert len({(r['video_id'],r['stage'],r['generation']) for r in rows})==len(rows)
    assert len({r['id'] for r in rows})==len(rows)
    for row in rows:
        assert 'claim_token' not in row
        assert row['failure_code'] is None or row['failure_code'] in allowed
        assert row['failure_class'] in {None,'transient','permanent','unknown'}
    finals=proof['audits']['final']
    for case in ['transcript_exhaust','unknown']:
        original=next(r for r in proof['audits'][case]['intents'] if r['stage']=='transcript')
        assert original==next(r for r in finals[case]['intents'] if r['id']==original['id'])
    for case in ['prep_transient','healthy','broker','transcript_exhaust','unknown','death']:
        assert finals[case]['learning_status']=='ready' and len(finals[case]['object_ids'])==1
    result={'project_ref':'sqlcckgdfxyrepqawahn','run':proof['run'],'verdict':'PASS',
            'audited_unique_intents':len(rows),'safe_allowlisted_failure_metadata':True,
            'duplicate_stage_generation':0,'duplicate_intent_id':0,'original_failed_history_unchanged':True,
            'one_object_each_successful_case':True,'prior_security_restart_evidence_preserved':True,
            'duplicate_before_due':True,'final_broker_cleanup_verified':True}
    (folder/'retry-evidence-audit-v6b2er.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
