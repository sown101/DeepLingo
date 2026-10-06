"""Read-only final stopped-run cleanup audit; does not resume/certify gates."""
import hashlib
import json
from pathlib import Path

from scripts.content.qualification import certify_phase2_v6b2f as proof
from scripts.content.qualification.diagnostics_v6b2fh2 import inventory
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process


def main():
    proof.hosted.guard(True)
    evidence = json.loads((proof.FOLDER / proof.TARGETED_ARTIFACT).read_text())
    assert evidence['verdict'] == 'BLOCKED'
    assert evidence['source_sha256'] == proof.source_hash()
    run = Run(Path(evidence['runtime_directory']))
    config = json.loads((run.directory / 'fixture.json').read_text())
    proof.hosted.guard(True, config)
    events = run.events()
    assert not any(e.get('event') == 'torn_record' for e in events)
    assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
    assert any(e.get('scenario_id') == 'cleanup' and e.get('status') == 'CLEANED' for e in events)
    from app.platform.supabase import supabase_service as db
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from redis import Redis

    def rows(table, **filters):
        query = db.schema('v3').table(table).select('*')
        for key, value in filters.items():
            query = query.eq(key, str(value))
        return query.execute().data or []

    ids = {v['id'] for v in config['videos'].values()}
    assert not any(r['id'] in ids for r in rows('videos'))
    assert not any(r['video_id'] in ids for r in rows('learner_videos'))
    assert not rows('video_work_intents')
    learner_counts = {
        'profiles': len(rows('profiles', id=config['user_id'])),
        'preferences': len(rows('user_language_preferences', user_id=config['user_id'])),
        'library': len(rows('learner_videos', user_id=config['user_id'])),
        'sessions': len(rows('learning_sessions', user_id=config['user_id'])),
        'security_activity': len(rows('session_activities', id=config['security_activity_id'])),
    }
    assert all(value == 0 for value in learner_counts.values())
    assert not any(str(u.id) == config['user_id'] for u in db.auth.admin.list_users())
    fingerprints = {name: proof.digest(sorted(rows(name), key=lambda r: r['id']))
                    for name in evidence['fingerprints_before']}
    assert fingerprints == evidence['fingerprints_before'] == evidence['cleanup']['fingerprints_after']
    broker = Redis.from_url(settings.REDIS_URL, socket_timeout=3, socket_connect_timeout=3)
    try:
        assert broker.ping()
        counts = {
            'queued': sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b'list'),
            'unacked': broker.hlen('unacked'),
            'unacked_index': broker.zcard('unacked_index'),
        }
        assert all(value == 0 for value in counts.values())
    finally:
        broker.close()
    inspect = celery_app.control.inspect(timeout=2)
    assert not any([inspect.active(), inspect.reserved(), inspect.scheduled(), inspect.ping()])
    diagnostics = inventory(run)
    assert all(item['status'] == 'COMPLETE' for item in diagnostics)
    journal = run.directory / 'journal.jsonl'
    assert journal.stat().st_size < 10 * 1024 * 1024
    result = {
        'run_id': evidence['run_id'], 'project_ref': config['project_ref'],
        'cleanup_audit': 'PASS', 'certification': 'BLOCKED — F24 fixture rejected; matrix incomplete',
        'db': 0, 'auth': 0, 'reserved': 0, 'retry_due': 0, 'owned_processes': 0,
        **counts, 'learner_counts': learner_counts,
        'shared_fingerprints_unchanged': True, 'fingerprints_after': fingerprints,
        'journal_records': len(events), 'journal_bytes': journal.stat().st_size,
        'journal_sha256': hashlib.sha256(journal.read_bytes()).hexdigest(),
        'diagnostics_count': len(diagnostics), 'diagnostic_integrity': 'PASS',
        'completed_gates': sorted(evidence['gates']),
        'source_sha256': proof.source_hash(), 'no_mutation_by_auditor': True,
    }
    (proof.FOLDER / 'phase2-final-stopped-cleanup-audit-v6b2f.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({key: result[key] for key in ['cleanup_audit', 'completed_gates', 'learner_counts',
        'queued', 'unacked', 'reserved', 'owned_processes', 'journal_bytes', 'diagnostic_integrity']}))


if __name__ == '__main__':
    main()
