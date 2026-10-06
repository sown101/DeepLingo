"""Read-only authorized B2-05 development preflight. No fixture creation/DDL."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, UTC
from scripts.content.qualification.qualify_hosted_prefork_v6b2f import guard, ROOT


def main():
    guard(True)
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from redis import Redis
    output={'project_ref':'sqlcckgdfxyrepqawahn','development_guard':True,
            'read_only':True,'at':datetime.now(UTC).isoformat()}
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    try:
        output['redis']={'reachable':broker.ping(),'queued':broker.llen('celery'),
            'unacked':broker.hlen('unacked'),'unacked_index':broker.zcard('unacked_index')}
        inspect=celery_app.control.inspect(timeout=3)
        output['workers']={key:getattr(inspect,key)() for key in
            ['ping','stats','active','reserved','scheduled','active_queues']}
    finally:broker.close()
    output['intents']=db.schema('v3').table('video_work_intents').select('id,state,video_id').execute().data or []
    videos=db.schema('v3').table('videos').select('id,metadata').execute().data or []
    output['stale_fixture_videos']=[r['id'] for r in videos if
        str((r.get('metadata') or {}).get('fixture_round','')).startswith('6B-2')]
    files=sorted((ROOT/'app').rglob('*.py'))+[ROOT/'scripts/content/run_content_worker.py',ROOT/'scripts/content/qualification/smoke_content_retry_v6b2e.py']
    output['production_files']={str(p.relative_to(ROOT)):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
        'mtime_utc':datetime.fromtimestamp(p.stat().st_mtime,UTC).isoformat()} for p in files}
    output['production_latest_mtime_utc']=max(v['mtime_utc'] for v in output['production_files'].values())
    output['safe_empty_preflight']=(not output['intents'] and not output['stale_fixture_videos']
        and not any(output['workers'].values()) and all(output['redis'][k]==0 for k in ['queued','unacked','unacked_index']))
    (ROOT/'docs/architecture/backend/remaining-b205-preflight.json').write_text(json.dumps(output,indent=2))
    print(json.dumps({k:v for k,v in output.items() if k!='production_files'}))
    if not output['safe_empty_preflight']:raise SystemExit('Preflight blocked; no mutations made')


if __name__=='__main__':main()
