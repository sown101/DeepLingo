"""Offline-only measurement and immutable evidence anchors; never opens vendors."""
import hashlib
import json
from pathlib import Path
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run


def business_hashes():
    paths=sorted((proof.ROOT/'app').rglob('*.py'))+[proof.ROOT/'scripts/content/run_content_worker.py',
        proof.ROOT/'scripts/content/qualification/smoke_content_retry_v6b2e.py']
    return {p.relative_to(proof.ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    evidence=json.loads((proof.FOLDER/'phase2-targeted-live-v6b2f.json').read_text())
    run=Run(evidence['runtime_directory']);path=run.directory/'journal.jsonl'
    raw=path.read_bytes();lines=raw.splitlines(keepends=True)
    records=run.events();assert not any(e.get('event')=='torn_record' for e in records)
    assert len(lines)==len(records)
    sizes=[len(line) for line in lines];largest=max(range(len(sizes)),key=sizes.__getitem__)
    growth=[];total=0;crossing=None
    for number,(row,line) in enumerate(zip(records,lines),1):
        total+=len(line)
        if row['event']=='WAIT_OBSERVATION':
            state=row.get('observations',{}).get('last_observed_state',{})
            growth.append({'record':number,'at':row['timestamp'],'scenario':row['scenario_id'],
                'bytes':len(line),'diagnostic_bytes':len(json.dumps(state,separators=(',',':')).encode()),
                'nested_wait_observations':sum(e.get('event')=='WAIT_OBSERVATION' for e in state.get('last_semantic_events',[]))})
        if total>10*1024*1024 and crossing is None:
            crossing={'record':number,'event':row['event'],'scenario':row['scenario_id'],
                'event_bytes':len(line),'journal_bytes':total}
    assert evidence['gates']['F11']['status']=='PASS'
    assert any(e.get('event')=='checkpoint' and e.get('scenario_id')=='F11' and
        e.get('status')=='RECOVERY_VERIFIED' for e in records)
    config=json.loads((run.directory/'fixture.json').read_text())
    # Capture this BEFORE changing any certification runtime bytes.
    assert config['source_sha256']==proof.hosted.source_hash()
    result={'offline':True,'hosted_connections':0,'run_id':evidence['run_id'],
        'journal_sha256':hashlib.sha256(raw).hexdigest(),'event_count':len(lines),
        'journal_bytes':len(raw),'average_event_bytes':sum(sizes)/len(sizes),
        'largest_event_bytes':sizes[largest],'largest_event_type':records[largest]['event'],
        'largest_diagnostic_bytes':max(e['diagnostic_bytes'] for e in growth),
        'first_cap_crossing':crossing,'diagnostic_growth':growth,
        'pre_h2_qualified_bundle':config['source_sha256'],'pre_h2_business_hashes':business_hashes(),
        'f11_integrity':'PASS','immutable_artifacts':{name:hashlib.sha256((proof.FOLDER/name).read_bytes()).hexdigest()
            for name in ['phase2-live-v6b2f.json','phase2-targeted-live-v6b2f.json',
                'phase2-targeted-cleanup-audit-v6b2f.json','phase2-targeted-stopped-cleanup-v6b2f.json']}}
    (proof.FOLDER/'phase2-h2-growth-baseline.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ['event_count','journal_bytes','average_event_bytes',
        'largest_event_bytes','largest_diagnostic_bytes','first_cap_crossing','f11_integrity']}))


if __name__=='__main__':main()
