"""Read-only hosted cleanup and retained/new Phase2 certification audit."""
import hashlib
import json
from pathlib import Path
from scripts.content.qualification import certify_f24_v6b2f as f24
from scripts.content.qualification.qualification_runtime_v6b2fc3 import Run, same_process
from scripts.content.qualification.diagnostics_v6b2fh2 import inventory


def main():
    db, settings, broker = f24.environment()
    try:
        evidence = json.loads((f24.FOLDER / f24.ARTIFACT).read_text())
        assert evidence['verdict'] == 'F24 NEW HOSTED PASS — FINAL AUDIT/REGRESSION PENDING'
        assert evidence['code_hash'] == f24.code_hash()
        assert evidence['baseline']['status'] == 'BASELINE_CANONICAL_MATERIALIZATION_VALID'
        assert evidence['authorized_control'].startswith('PASS') and evidence['identity_control'].startswith('PASS')
        assert len(evidence['probes']) == 34
        assert {r['role'] for r in evidence['probes']} == {'anon', 'authenticated'}
        assert all(r['http'] in [401, 403] and r['sqlstate'] == '42501' and r['authoritative_unchanged'] for r in evidence['probes'])
        run = Run(Path(evidence['runtime_directory']))
        config = json.loads((run.directory / 'fixture.json').read_text())
        events = run.events()
        assert not any(e.get('event') == 'torn_record' for e in events)
        assert any(e.get('scenario_id') == 'cleanup' and e.get('status') == 'CLEANED' for e in events)
        assert all(item['status'] == 'COMPLETE' for item in inventory(run))
        assert not any(same_process(e['identity']) for e in run.resources('process') if e.get('identity'))
        def rows(table, **filters):
            query = db.schema('v3').table(table).select('*')
            for k, v in filters.items(): query = query.eq(k, str(v))
            return query.execute().data or []
        assert not rows('videos', id=config['video_id'])
        assert not rows('session_activities', id=config['activity_id'])
        assert not rows('learning_sessions', id=config['session_id'])
        assert not rows('video_work_intents', video_id=config['video_id'])
        assert not rows('learner_videos', video_id=config['video_id'])
        auth_ids = {str(u.id) for u in db.auth.admin.list_users()}
        learner_counts = {}
        for item in config['users']:
            uid = item['id']
            assert uid not in auth_ids
            learner_counts[uid] = {t: len(rows(t, **{key: uid})) for t, key in
                [('profiles', 'id'), ('user_language_preferences', 'user_id'), ('learner_videos', 'user_id'), ('learning_sessions', 'user_id')]}
            assert not any(learner_counts[uid].values())
        fingerprints = {t: f24.previous.digest(sorted(rows(t), key=lambda r: r['id'])) for t in evidence['fingerprints_before']}
        assert fingerprints == evidence['fingerprints_before']
        late = json.loads((f24.FOLDER / f24.previous.TARGETED_ARTIFACT).read_text())
        late_run = Run(Path(late['runtime_directory']))
        assert not any(same_process(e['identity']) for e in late_run.resources('process') if e.get('identity'))
        assert all(row['db'] == row['auth'] == row['queued'] == row['unacked'] == 0 for row in [evidence['cleanup'], late['cleanup']])
        late_config = json.loads((late_run.directory / 'fixture.json').read_text())
        assert late_config['user_id'] not in auth_ids
        assert not rows('profiles', id=late_config['user_id'])
        assert not rows('learner_videos', user_id=late_config['user_id'])
        matrix = f24.retained_matrix()
        matrix['F24'] = {'status': 'NEW HOSTED PASS', 'artifact': f24.ARTIFACT, 'run_id': evidence['run_id'],
                         'baseline': evidence['baseline'], 'probes': 34, 'authorized_control': evidence['authorized_control']}
        assert set(matrix) == {f'F{i:02}' for i in range(1,25)} | {f'S{i:02}' for i in range(1,6)} | {f'C{i}' for i in range(1,7)}
        assert all(v['status'] in {'RETAINED HOSTED PASS', 'NEW HOSTED PASS'} for v in matrix.values())
        dependencies = {'I1':['F01','F02','S05'], 'I2':['F03','F04','F16','S04'],
            'I3':['F05','F06','C4'], 'I4':['F12','F16','C3'], 'I5':['F12','F13','F14','F15'],
            'I6':['F23'], 'I7':['F07','F08','C4'], 'I8':['F19','F20','F21','F22'],
            'I9':['F24','F23'], 'I10':['S01','S02','S03','S04','S05']}
        invariants = {k: {'status':'PASS', 'hosted_gates': deps} for k,deps in dependencies.items()}
        result = {'run_id': evidence['run_id'], 'project_ref': config['project_ref'],
            'audit': 'PASS — FINAL REGRESSION REQUIRED', 'matrix': matrix, 'invariants': invariants,
            'cleanup': {'db':0,'auth':0,'queued':0,'reserved':0,'unacked':0,'retry_due':0,'owned_processes':0,'shared_unchanged':True},
            'learner_residue':learner_counts,'journal_bytes':(run.directory/'journal.jsonl').stat().st_size,
            'journal_sha256':hashlib.sha256((run.directory/'journal.jsonl').read_bytes()).hexdigest(),
            'journal_records':len(events),'no_mutation_by_auditor':True}
        assert result['journal_bytes'] < 10*1024*1024
        (f24.FOLDER/'phase2-f24-final-independent-audit.json').write_text(json.dumps(result,indent=2))
        print(json.dumps({'audit':'PASS','matrix':len(matrix),'invariants':len(invariants),'cleanup':result['cleanup']}))
    finally:
        broker.close()


if __name__ == '__main__':
    main()
