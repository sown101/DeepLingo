"""Exact deleted-fixture receipt cleanup; no queue/key purge or unrelated writes."""
import json
import argparse
from pathlib import Path
from redis import Redis
from scripts.content.qualification.diagnose_broker_v6b2er import ROOT, config
from scripts.content.qualification.inspect_content_cutover_v6b2b import message
from app.platform.config import settings
from app.platform.supabase import supabase_service as db


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',type=Path,default=ROOT/'docs/architecture/backend/admission-timing-v6b2er.json')
    parser.add_argument('--output',type=Path,default=ROOT/'docs/architecture/backend/admission-broker-cleanup-v6b2er.json')
    args=parser.parse_args()
    result={'config':config('cleanup'),'removed':[],'unrelated_messages_modified':0,'purge':False,'verified':False}
    proof=json.loads(args.proof.read_text())
    owned=({row['id'] for row in proof['persisted_intents']} if 'persisted_intents' in proof else
           {row['id'] for case in proof['audit_before_cleanup'].values() for row in case['intents']})
    assert proof.get('cleanup_db_residue',proof.get('cleanup',{}).get('db_residue'))==0
    assert proof['project_ref']=='sqlcckgdfxyrepqawahn'
    assert not db.schema('v3').table('video_work_intents').select('id').in_('id',list(owned)).execute().data
    broker=Redis.from_url(settings.REDIS_URL,socket_connect_timeout=5,socket_timeout=5,retry_on_timeout=False)
    try:
        assert broker.ping()
        keys=list(broker.scan_iter(count=100));assert len(keys)<=1000
        lists=[k for k in keys if broker.type(k)==b'list']
        def ours(raw):
            item=message(raw)
            return item if item['task'] in {'deeplingo.process_prepared_video_v3','deeplingo.prepare_video_learning_content'} and len(item['content_uuid_args'])==1 and item['content_uuid_args'][0] in owned else None
        for key in lists:
            assert broker.llen(key)<=500
            for raw in broker.lrange(key,0,499):
                item=ours(raw)
                if item:
                    # Compare exact serialized receipt. Unknown outcomes are
                    # reconciled by the final read, never a whole-queue delete.
                    count=broker.lrem(key,1,raw)
                    result['removed'].append({'queue':key.decode(),'task_id':item['id'],'intent_id':item['content_uuid_args'][0],'count':count})
        remaining=[]
        for key in lists:
            remaining.extend(i for raw in broker.lrange(key,0,499) if (i:=ours(raw)))
        unacked=[]
        for key in keys:
            if key.endswith(b'unacked') and broker.type(key)==b'hash':
                for raw in broker.hgetall(key).values():
                    envelope,_,_=json.loads(raw)
                    if ours(json.dumps(envelope)):unacked.append(ours(json.dumps(envelope)))
        result['test_queued']=len(remaining);result['test_unacked']=len(unacked)
        result['verified']=not remaining and not unacked
        result['total_queued']=sum(broker.llen(k) for k in lists)
    except Exception as exc:result['error_type']=type(exc).__name__
    path=args.output
    path.write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
    if not result['verified']:raise SystemExit(1)


if __name__=='__main__':main()
