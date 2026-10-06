"""Bounded, read-only direct broker cleanup inventory; no Celery publication."""
import json
from pathlib import Path
from redis import Redis
from scripts.content.qualification.smoke_content_retry_v6b2e import guard, ROOT
from scripts.content.qualification.inspect_content_cutover_v6b2b import message
from app.platform.config import settings


def main():
    guard()
    result={'project_ref':'sqlcckgdfxyrepqawahn','purge':False,'queued':None,'unacked':None,'inventory_verified':False}
    broker=Redis.from_url(settings.REDIS_URL,socket_connect_timeout=5,socket_timeout=5,retry_on_timeout=False)
    try:
        result['ping']=broker.ping()
        result['queued']=[];result['unacked']=[]
        keys=list(broker.scan_iter(count=100))
        assert len(keys)<=1000
        for key in keys:
            kind=broker.type(key)
            if kind==b'list':
                assert broker.llen(key)<=500
                result['queued'].extend(message(v) for v in broker.lrange(key,0,499))
            elif kind==b'hash' and key.endswith(b'unacked'):
                assert broker.hlen(key)<=500
                for raw in broker.hgetall(key).values():
                    envelope,_,_=json.loads(raw)
                    result['unacked'].append(message(json.dumps(envelope)))
        assert not result['queued'] and not result['unacked']
        result['inventory_verified']=True
        result['verdict']='PASS'
    except Exception as exc:
        result['verdict']='BLOCKED'
        result['error_type']=type(exc).__name__
        result['cause_type']=type(exc.__cause__).__name__ if exc.__cause__ else None
    path=ROOT/'docs/architecture/backend/content-retry-broker-cleanup-v6b2e.json'
    path.write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)
    if result['verdict']!='PASS':raise SystemExit(1)


if __name__=='__main__':main()
