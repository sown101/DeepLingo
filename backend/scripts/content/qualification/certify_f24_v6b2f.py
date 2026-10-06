"""Narrow authorized F24 corrective; never executes other fault scenarios or DDL."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
from uuid import UUID, uuid4

from scripts.content.qualification import certify_phase2_v6b2f as previous
from scripts.content.qualification.f24_canonical_fixture_v6b2f import (
    persist_baseline,
    reliability_attacks,
)
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process
from scripts.content.qualification.diagnostics_v6b2fh2 import atomic_json, inventory

FOLDER = previous.FOLDER
ARTIFACT = 'phase2-f24-live-v6b2f.json'


def code_hash():
    files = [Path(__file__), Path(__file__).with_name('f24_canonical_fixture_v6b2f.py')]
    return previous.digest({p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files})


def retained_matrix():
    from scripts.content.qualification.plan_phase2_resume_v6b2fh2 import build_h2_plan
    plan = build_h2_plan()
    late = json.loads((FOLDER / previous.TARGETED_ARTIFACT).read_text())
    assert late['source_sha256'] == previous.source_hash()
    assert late['run_id'] == 'd00c5d3e-ea8f-484d-87ec-a3202305a8cc'
    cleanup = json.loads((FOLDER / 'phase2-final-stopped-cleanup-audit-v6b2f.json').read_text())
    run = Run(Path(late['runtime_directory']))
    assert hashlib.sha256((run.directory / 'journal.jsonl').read_bytes()).hexdigest() == cleanup['journal_sha256']
    assert cleanup['cleanup_audit'] == 'PASS' and cleanup['shared_fingerprints_unchanged']
    events = run.events()
    result = {k: {'status': 'RETAINED HOSTED PASS', 'provenance': v}
              for k, v in plan['scenarios'].items() if k.startswith(('F', 'S', 'C'))
              and v['classification'] in {'RETAINED PASS', 'NEW HOSTED PASS'}}
    # Preserve F11's explicit owner classification; it was not rerun.
    result['F11']['status'] = 'NEW HOSTED PASS'
    for key, gate in late['gates'].items():
        assert gate['status'] == 'PASS'
        assert any(e.get('event') == 'checkpoint' and e.get('scenario_id') == key
                   and e.get('status') == 'RECOVERY_VERIFIED' for e in events)
        result[key] = {'status': 'RETAINED HOSTED PASS', 'artifact': previous.TARGETED_ARTIFACT,
                       'run_id': late['run_id'], 'details': gate['details']}
    death = next(r for r in late['audit_before_cleanup']['death']['intents'] if r['stage'] == 'transcript')
    claims = [e for e in late['events'] if e.get('kind') == 'claim' and e.get('intent_id') == death['id']]
    assert [r['epoch'] for r in claims] == [1, 2, 3]
    assert len({r['token_fingerprint'] for r in claims}) == 3
    assert death['claim_epoch'] == 3 and death['generation'] == 1 and death['recovery_count'] == 1
    assert len(late['audit_before_cleanup']['death']['object_ids']) == 1
    duplicate = [e for e in late['events'] if e.get('kind') == 'task_finished'
                 and isinstance(e.get('result'), dict) and e['result'].get('work_intent_id') == death['id']
                 and e['result'].get('status') == 'not_claimed' and e['at'] > '2026-10-02T11:46:40']
    assert duplicate
    for key in ['C3', 'C4']:
        result[key] = {'status': 'RETAINED HOSTED PASS', 'artifact': previous.TARGETED_ARTIFACT,
                       'same_intent': death['id'], 'duplicate_receipt': duplicate[-1]['task_id']}
    assert len(result) == 34 and 'F24' not in result
    return result


def environment():
    previous.hosted.guard(True)
    retained_matrix()
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from redis import Redis
    broker = Redis.from_url(settings.REDIS_URL, socket_timeout=3, socket_connect_timeout=3)
    assert broker.ping()
    assert sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b'list') == 0
    assert broker.hlen('unacked') == broker.zcard('unacked_index') == 0
    inspect = celery_app.control.inspect(timeout=2)
    assert not any([inspect.ping(), inspect.active(), inspect.reserved(), inspect.scheduled()])
    assert not db.schema('v3').table('video_work_intents').select('id').execute().data
    return db, settings, broker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--authorized-f24-development', action='store_true')
    args = parser.parse_args()
    assert args.preflight or args.authorized_f24_development
    db, settings, broker = environment()

    def rows(table, **filters):
        query = db.schema('v3').table(table).select('*')
        for key, value in filters.items():
            query = query.eq(key, str(value))
        return query.execute().data or []

    def fingerprint():
        return {t: previous.digest(sorted(rows(t), key=lambda r: r['id'])) for t in
                ['videos', 'video_transcripts', 'transcript_segments', 'concepts', 'learning_objects', 'session_activities']}

    before = fingerprint()
    assert before == json.loads((FOLDER / previous.TARGETED_ARTIFACT).read_text())['fingerprints_before']
    source = rows('learning_objects', id='8468146d-ee1b-44e9-939b-099188b1d2e5')
    assert len(source) == 1  # Qualified A09 trusted source; read only.
    if args.preflight:
        broker.close()
        print(json.dumps({'preflight': 'PASS', 'project_ref': 'sqlcckgdfxyrepqawahn',
                          'shared_fingerprints': before, 'retained_gates': 34, 'code_hash': code_hash()}))
        return
    qualification = json.loads((FOLDER / 'phase2-f24-offline-qualification.json').read_text())
    assert qualification['status'] == 'PASS' and qualification['code_hash'] == code_hash()
    import httpx
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.bootstrap.wiring.learning import get_activity_generation_service
    from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.learning.domain.activity_builders import ActivityGenerationError
    from app.modules.learning.application.persistence import validate_canonical_materialization
    run = Run.create(scope='authorized-development')
    nonce = uuid4().hex
    config = {'project_ref': 'sqlcckgdfxyrepqawahn', 'nonce': nonce, 'users': [],
              'video_id': str(uuid4()), 'session_id': str(uuid4()), 'activity_id': str(uuid4()),
              'source_learning_object_id': source[0]['id']}
    private = run.directory / 'fixture.json'
    def manifest(): atomic_json(private, config)
    manifest()
    evidence = {'run_id': run.manifest['run_id'], 'project_ref': config['project_ref'],
                'code_hash': code_hash(), 'fingerprints_before': before, 'probes': [],
                'fixture_ids': {}, 'verdict': 'RUNNING', 'runtime_directory': str(run.directory)}
    def save(): atomic_json(FOLDER / ARTIFACT, evidence)
    save()
    tokens = {}
    try:
        for label in ['A', 'B']:
            item = {'label': label, 'email': f'f24.{nonce}.{label.lower()}@example.invalid'}
            config['users'].append(item); manifest()
            password = secrets.token_hex(24)
            item['id'] = str(db.auth.admin.create_user({'email': item['email'], 'password': password, 'email_confirm': True}).user.id)
            manifest(); run.own('auth_user', item['id'])
            signed = httpx.post(settings.SUPABASE_URL + '/auth/v1/token?grant_type=password',
                headers={'apikey': settings.SUPABASE_KEY}, json={'email': item['email'], 'password': password}, timeout=30)
            assert signed.status_code == 200
            tokens[label] = signed.json()['access_token']
            db.schema('v3').table('profiles').insert({'id': item['id'], 'display_name': 'F24_' + nonce}).execute()
        users = {label: get_jwt_verifier().verify(token) for label, token in tokens.items()}
        assert all(str(users[item['label']].id) == item['id'] for item in config['users'])
        vid, sid, aid = config['video_id'], config['session_id'], config['activity_id']
        run.own('video', vid)
        run.own('activity', aid, observations={'session_id': sid})
        db.schema('v3').table('videos').insert({'id': vid, 'source': 'youtube', 'external_video_id': nonce[:11],
            'original_language_code': 'en', 'title': 'Disposable F24',
            'metadata': {'fixture_round': '6B-2F-F24', 'fixture_run': nonce}}).execute()
        work = VideoWorkIntentRepository(db)
        admitted = work.admit(user_id=users['A'].id, video_id=UUID(vid), action='import')
        assert admitted.intent_id is not None
        config['intent_id'] = str(admitted.intent_id); manifest(); run.own('intent', config['intent_id'])
        db.schema('v3').table('learning_sessions').insert({'id': sid, 'user_id': str(users['A'].id),
            'language_code': 'en', 'type': 'practice', 'goal': {'fixture_round': '6B-2F-F24', 'fixture_run': nonce}}).execute()
        db.schema('v3').table('session_activities').insert({'id': aid, 'session_id': sid,
            'concept_id': source[0]['concept_id'], 'learning_object_id': source[0]['id'], 'activity_type': 'mcq', 'position': 1}).execute()
        generation = get_activity_generation_service(); activities = SessionActivityRepository(db)
        baseline = persist_baseline(generation, activities, users['A'], UUID(aid))
        assert baseline.status.value == 'persisted'
        canonical = baseline.persisted_activity.session_activity
        validate_canonical_materialization(canonical, generation.build_request(users['A'], UUID(aid)))
        evidence['fixture_ids'] = {k: config[k] for k in ['video_id', 'session_id', 'activity_id', 'intent_id']}
        evidence['baseline'] = {'status': 'BASELINE_CANONICAL_MATERIALIZATION_VALID',
            'payload_hash': previous.digest(canonical.prompt_payload),
            'provenance_hash': previous.digest(canonical.prompt_payload['_materialization']['provenance']),
            'expected_hash': previous.digest(canonical.expected_response_payload), 'service_result': baseline.status.value}
        run.checkpoint('F24', 'PRECONDITION_VERIFIED', observations=evidence['baseline']); save()

        def authoritative():
            return {'intent': rows('video_work_intents', video_id=vid), 'activities': rows('session_activities', session_id=sid),
                    'session': rows('learning_sessions', id=sid), 'library': rows('learner_videos', video_id=vid)}
        original = previous.digest(authoritative())
        try:
            generation.build_request(users['B'], UUID(aid))
            raise AssertionError('SECURITY/AUTHORITY DEFECT: foreign principal accepted')
        except ActivityGenerationError:
            assert previous.digest(authoritative()) == original
            evidence['identity_control'] = 'PASS — verified real B principal denied A activity'
        prompt = canonical.prompt_payload
        for role, credential in [('anon', settings.SUPABASE_KEY), ('authenticated', tokens['A'])]:
            headers = {'apikey': settings.SUPABASE_KEY, 'Authorization': 'Bearer ' + credential,
                       'Content-Profile': 'v3', 'Accept-Profile': 'v3'}
            attacks = [('intent.' + field, 'PATCH', 'video_work_intents?id=eq.' + config['intent_id'], {field: value})
                       for field, value in reliability_attacks().items()]
            attacks += [
                ('failure_rpc', 'POST', 'rpc/record_content_work_failure', {'p_intent_id': config['intent_id'],
                    'p_claim_token': str(uuid4()), 'p_claim_epoch': 1, 'p_failure_class': 'unknown',
                    'p_failure_code': 'unknown_failure', 'p_explicit_retry': True}),
                ('prompt', 'PATCH', 'session_activities?id=eq.' + aid, {'prompt_payload': {'forged': True}}),
                ('expected_answer', 'PATCH', 'session_activities?id=eq.' + aid, {'expected_response_payload': {'correct_option': 3}}),
                ('provenance', 'PATCH', 'session_activities?id=eq.' + aid,
                    {'prompt_payload': {**prompt, '_materialization': {**prompt['_materialization'], 'provenance': {'forged': True}}}}),
                ('materialization_rpc', 'POST', 'rpc/materialize_session_activity_if_absent',
                    {'p_user_id': str(users['A'].id), 'p_session_activity_id': aid,
                     'p_prompt_payload': prompt, 'p_expected_response_payload': canonical.expected_response_payload}),
                ('new_intent', 'POST', 'video_work_intents', {'id': str(uuid4()), 'video_id': vid,
                    'stage': 'transcript', 'generation': 999, 'state': 'pending'}),
                ('new_activity', 'POST', 'session_activities', {'id': str(uuid4()), 'session_id': sid,
                    'concept_id': source[0]['concept_id'], 'learning_object_id': source[0]['id'], 'activity_type': 'mcq', 'position': 2}),
            ]
            for label, method, path, body in attacks:
                response = httpx.request(method, settings.SUPABASE_URL + '/rest/v1/' + path,
                                         headers=headers, json=body, timeout=30)
                unchanged = previous.digest(authoritative()) == original
                result = {'role': role, 'target': label, 'http': response.status_code,
                          'sqlstate': response.json().get('code'), 'authoritative_unchanged': unchanged}
                evidence['probes'].append(result); save()
                run.event('ROLE_PROBE', component='controller', scenario_id='F24', observations=result)
                assert unchanged and response.status_code in [401, 403] and result['sqlstate'] == '42501', 'SECURITY/AUTHORITY DEFECT'
        control = persist_baseline(generation, activities, users['A'], UUID(aid))
        assert control.status.value == 'reused' and previous.digest(authoritative()) == original
        evidence['authorized_control'] = 'PASS — real service canonical reuse'
        evidence['persistence_before_cleanup'] = {'authoritative_hash': original,
            'intent_ids': [r['id'] for r in rows('video_work_intents', video_id=vid)],
            'activity_ids': [r['id'] for r in rows('session_activities', session_id=sid)],
            'canonical_hash': evidence['baseline']['payload_hash']}
        evidence['verdict'] = 'F24 PROBES PASS — CLEANUP/FINAL AUDIT PENDING'; save()
    except Exception as exc:
        evidence['verdict'] = 'BLOCKED'
        evidence['failure_type'] = type(exc).__name__
        evidence['failure_category'] = 'SECURITY/AUTHORITY DEFECT' if 'SECURITY/AUTHORITY' in str(exc) else 'HARNESS/PRECONDITION'
        save()
        raise
    finally:
        sid, vid = config['session_id'], config['video_id']
        sessions = rows('learning_sessions', id=sid)
        if sessions:
            assert sessions[0]['goal']['fixture_run'] == nonce
            assert sessions[0]['user_id'] == config['users'][0]['id']
            assert all(r['id'] == config['activity_id'] for r in rows('session_activities', session_id=sid))
            db.schema('v3').table('learning_sessions').delete().eq('id', sid).execute()
        videos = rows('videos', id=vid)
        if videos:
            assert videos[0]['metadata']['fixture_run'] == nonce
            assert not rows('learning_objects', video_id=vid)
            assert all(r['user_id'] == config['users'][0]['id'] for r in rows('learner_videos', video_id=vid))
            db.schema('v3').table('videos').delete().eq('id', vid).execute()
        for item in config['users']:
            if item['label'] in tokens:
                out = httpx.post(settings.SUPABASE_URL + '/auth/v1/logout?scope=global',
                    headers={'apikey': settings.SUPABASE_KEY, 'Authorization': 'Bearer ' + tokens[item['label']]}, timeout=30)
                assert out.status_code in [200, 204]
            matches = [u for u in db.auth.admin.list_users() if u.email == item['email']]
            for user in matches:
                assert not item.get('id') or str(user.id) == item['id']
                db.auth.admin.delete_user(str(user.id))
        assert fingerprint() == before
        assert not rows('videos', id=vid) and not rows('learning_sessions', id=sid)
        assert not rows('session_activities', id=config['activity_id']) and not rows('video_work_intents', video_id=vid)
        assert not any(u.email in {x['email'] for x in config['users']} for u in db.auth.admin.list_users())
        assert broker.llen('celery') == broker.hlen('unacked') == broker.zcard('unacked_index') == 0
        assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
        evidence['cleanup'] = {'db': 0, 'auth': 0, 'queued': 0, 'unacked': 0,
                               'owned_processes': 0, 'shared_unchanged': True, 'no_purge': True}
        run.checkpoint('cleanup', 'CLEANED', observations=evidence['cleanup'])
        assert all(x['status'] == 'COMPLETE' for x in inventory(run))
        save(); broker.close()
    evidence['verdict'] = 'F24 NEW HOSTED PASS — FINAL AUDIT/REGRESSION PENDING'
    save()
    print(json.dumps({'run_id': evidence['run_id'], 'verdict': evidence['verdict'], 'probes': len(evidence['probes']), 'cleanup': evidence['cleanup']}))


if __name__ == '__main__':
    main()
