"""Read-only targeted resume preflight; no fixture, queue or schema mutation."""
import json
from datetime import UTC, datetime
from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.plan_phase2_resume_v6b2fh2 import build_h2_plan


def main():
    proof.hosted.guard(True)
    plan=build_h2_plan()  # immutable originals + F11 + unchanged business/topology sources
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from redis import Redis
    import celery
    assert celery.__version__=='5.4.0'
    broker=Redis.from_url(settings.REDIS_URL,socket_timeout=3,socket_connect_timeout=3)
    try:
        redis={'reachable':broker.ping(),'queued':sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k)==b'list'),
            'unacked':broker.hlen('unacked'),'unacked_index':broker.zcard('unacked_index')}
        inspect=celery_app.control.inspect(timeout=3)
        workers={name:getattr(inspect,name)() for name in ['ping','stats','active','reserved','scheduled','active_queues']}
    finally:broker.close()
    def rows(name):return db.schema('v3').table(name).select('*').execute().data or []
    snapshots={name:rows(name) for name in ['videos','video_transcripts','transcript_segments','concepts','learning_objects','session_activities']}
    stale=[r['id'] for r in snapshots['videos'] if str((r.get('metadata') or {}).get('fixture_round','')).startswith('6B-2')]
    intents=rows('video_work_intents')
    result={'at':datetime.now(UTC).isoformat(),'project_ref':'sqlcckgdfxyrepqawahn','read_only':True,
        'production_bundle_matches_offline':plan['business_bundle_matches'],
        'certification_runtime_changed':True,'F11_retained':plan['f11_integrity'],
        'corrected_targeted_harness_sha256':proof.source_hash(),'linux':True,'celery_version':celery.__version__,
        'redis':redis,'workers':workers,'active_intents':len(intents),'stale_manifest_videos':stale,
        'shared_fingerprints':{name:proof.digest(sorted(value,key=lambda r:r['id'])) for name,value in snapshots.items()}}
    result['safe']=not intents and not stale and not any(workers.values()) and all(redis[k]==0 for k in ['queued','unacked','unacked_index'])
    (proof.FOLDER/'phase2-h2-resume-preflight-v6b2f.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
    assert result['safe'], 'Unclean preflight; no mutation performed'


if __name__=='__main__':main()
