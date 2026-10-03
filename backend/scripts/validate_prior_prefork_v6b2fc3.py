"""Retained scoped evidence audit; no hosted access and no automatic rerun."""
from datetime import datetime
import json
from pathlib import Path


def main():
    root=Path(__file__).resolve().parents[1]/'docs/architecture/backend'
    saved=json.loads((root/'prefork-hosted-live-v6b2f.json').read_text())
    audit=json.loads((root/'prefork-hosted-interruption-cleanup-v6b2f.json').read_text())
    events=saved['events'];parent=saved['topology']['parent']
    assert saved['gates']=={'P0':'PASS','P1':'PASS','P2':'PASS','both_stages_fencing':'PASS'}
    assert parent==410 and 'prefork' in saved['topology']['pool']
    for case in ['smoke_a','smoke_b']:
        row=audit['audit_before_cleanup'][case]
        assert row['product']['learning_status']=='ready' and len(row['object_ids'])==row['transcripts']==1
        assert all(i['state']=='completed' for i in row['intents'])
    for case in ['hang_p1','hang_prep_p2','hang_p2']:
        hang=next(e for e in events if e['kind']=='hang' and e['case']==case)
        assert any(e['kind']=='child_started' and e['parent']==parent and
                   datetime.fromisoformat(e['at'])>datetime.fromisoformat(hang['at']) for e in events)
        snap=saved['snapshots'][case+'_recovered_fenced']
        intent=next(i for i in snap['intents'] if i['id']==hang['intent_id'])
        assert intent['claim_epoch']==2 and intent['generation']==1 and intent['state']=='completed' and intent['recovery_count']==1
        claims=[e for e in events if e['kind']=='claim' and e['intent_id']==intent['id']]
        assert [e['epoch'] for e in claims]==[1,2]
        assert claims[0]['token_fingerprint']!=claims[1]['token_fingerprint']
        assert snap['learning_status']=='ready' and len(snap['object_ids'])==1
    reserved={r['id'] for r in saved['starvation_reserved']}
    assert reserved and all(any(e['kind']=='task_finished' and e.get('task_id')==receipt for e in events) for receipt in reserved)
    result={'round':'6B-2F-C3','classification':'RETAIN PRIOR SCOPED PASS — NOT COMPLETE B2-05',
            'prior_run':saved['nonce'],'prior_source_sha256':saved['source_sha256'],
            'production_runtime_changes_in_c3':False,
            'retained':{'P0':'VALID','P1':'VALID','P2':'VALID','transcript_fencing':'VALID','preparation_fencing':'VALID'},
            'limitations':['Original full worker log/private claim-token files lost; retained checkpoint/events and before-cleanup DB audit support scoped results.',
                           'Repeated-hang/no-resurrection/final healthy incomplete; not promoted.',
                           'No new hosted proof; old fixture rows were cleaned, not resumable.'],
            'remaining_hosted':['transcript repeated hangs to4','preparation repeated hangs to3','later Beat cycles no resurrection','healthy after kills','cleanup and regression']}
    (root/'prior-evidence-validity-v6b2fc3.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':main()
