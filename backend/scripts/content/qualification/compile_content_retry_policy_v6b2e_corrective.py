"""Opt-in isolated real PostgreSQL proof. Never imports backend settings/credentials.

Run with WSL Python against a task-owned UNIX-socket cluster from the runtime script.
The representative base schema is intentionally not Supabase auth/RLS certification.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
OLD = ROOT / 'supabase/migrations/20261001041627_content_retry_policy_v6b2e.sql'
NEW = ROOT / 'supabase/migrations/20261001115831_content_retry_policy_v6b2e_corrective.sql'
OLD_HASH = '81f927d956394bc5939db02bc18b36e853f8fb6175d53bff3b3cf98dece1570e'


def prerequisite_sql():
    base = (ROOT / 'scripts/content/qualification/fixtures/content_retry_prerequisites_v6b2e_corrective.sql').read_text()
    b = (ROOT / 'supabase/migrations/20260929110100_durable_content_work_intents_v6b2b.sql').read_text()
    c = (ROOT / 'supabase/migrations/20260930040000_content_worker_lease_fencing_v6b2c.sql').read_text()
    d = (ROOT / 'supabase/migrations/20261001090000_activity_materialization_cas_v6b2d.sql').read_text()
    # Apply exact existing 2B, exact 2C ownership DDL/functions used by this slice,
    # old failure writer and exact 2D prerequisite function. No fake retry/claim RPC.
    ownership = c[:c.index('create function v3.write_claimed_transcript_track(')]
    old_failure = c[c.index('create function v3.fail_claimed_content_work('):]
    old_failure = old_failure[:old_failure.index('-- Retire')]
    materialization = d[d.index('create function v3.materialize_session_activity_if_absent('):]
    materialization = materialization[:materialization.index('-- Failure must')]
    return base + b + ownership + old_failure + materialization + """
revoke all on function v3.lock_current_content_claim(uuid,uuid,bigint,text) from public,anon,authenticated;
grant execute on function v3.lock_current_content_claim(uuid,uuid,bigint,text) to service_role;
"""


class PostgreSQL:
    def __init__(self, runtime):
        self.runtime = Path(runtime)
        if not re.fullmatch(r'/tmp/deeplingo-2ec-pg\.[A-Za-z0-9]{6}', str(self.runtime)):
            raise ValueError('Only task-owned isolated runtime path allowed')
        if not (self.runtime / 'cluster/postmaster.pid').is_file():
            raise ValueError('Task-owned cluster must be running')
        self.command = [str(self.runtime / 'runtime/usr/lib/postgresql/16/bin/psql'),
            '-X', '-qAt', '-h', str(self.runtime / 'socket'), '-p', '55432',
            '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-v', 'VERBOSITY=verbose']
        import os
        self.env = os.environ | {'LD_LIBRARY_PATH': str(self.runtime / 'runtime/usr/lib/x86_64-linux-gnu')}
        if self.scalar("select exists(select 1 from pg_database where datname='deeplingo_2ec_isolated');") == 'f':
            self.sql('create database deeplingo_2ec_isolated;')
        self.command[self.command.index('-d') + 1] = 'deeplingo_2ec_isolated'
        assert self.scalar("select current_database();") == 'deeplingo_2ec_isolated'

    def result(self, sql):
        return subprocess.run(self.command, input=sql, text=True, capture_output=True, env=self.env, timeout=40)

    def sql(self, sql):
        value = self.result(sql)
        if value.returncode:
            raise RuntimeError(value.stderr)
        return value.stdout.strip()

    def scalar(self, sql):
        lines = self.sql(sql).splitlines()
        return lines[-1] if lines else ''

    def data(self, sql):
        return json.loads(self.scalar(sql))

    def reset(self):
        # This method cannot point at a network/hosted DB. Reset owned fixture only.
        self.sql('drop schema if exists v3 cascade; drop schema if exists extensions cascade;')
        self.sql('drop role if exists anon; drop role if exists authenticated; drop role if exists service_role;')
        self.sql(prerequisite_sql())


def fixture(pg, stage='transcript', epoch=0, state='pending', due=0):
    video, intent = str(uuid4()), str(uuid4())
    processing = 'pending' if stage == 'transcript' else 'transcript_ready'
    pg.sql(f"""insert into v3.videos(id,processing_status) values('{video}','{processing}');
insert into v3.video_work_intents(id,video_id,stage,generation,state,claim_epoch,next_retry_at)
values('{intent}','{video}','{stage}',1,'{state}',{epoch},clock_timestamp()+make_interval(secs=>{due}));""")
    return video, intent


def claim_sql(intent, lease=2100):
    return f"set role service_role; select v3.claim_leased_content_work('{intent}','fixture-v1',{lease});"


def claim(pg, intent):
    value = pg.scalar(claim_sql(intent))
    return json.loads(value) if value else None


def row(pg, intent):
    return pg.data(f"select to_jsonb(i) from v3.video_work_intents i where id='{intent}';")


def failure_sql(owner, category='transient', code='transient_timeout', explicit=True):
    return (f"set role service_role; select v3.record_content_work_failure('{owner['id']}',"
        f"'{owner['claim_token']}',{owner['claim_epoch']},'{category}','{code}',{str(explicit).lower()});")


def run(runtime, output):
    assert hashlib.sha256(OLD.read_bytes()).hexdigest() == OLD_HASH
    pg = PostgreSQL(runtime)
    evidence = {'at': datetime.now(timezone.utc).isoformat(), 'scope': 'isolated UNIX socket PostgreSQL only',
        'postgres': pg.scalar('select version();'), 'original_sha256': OLD_HASH,
        'corrective_file': NEW.name, 'corrective_sha256': hashlib.sha256(NEW.read_bytes()).hexdigest(),
        'hosted_mutations': 0, 'gates': {}}
    gates = evidence['gates']
    pg.reset()
    failed = pg.result(OLD.read_text())
    assert failed.returncode and '42601' in failed.stderr and 'syntax error at end of input' in failed.stderr
    assert pg.scalar("select count(*) from information_schema.columns where table_schema='v3' and column_name='next_retry_at';") == '0'
    gates['original_reproduced'] = {'sqlstate': '42601', 'error': failed.stderr, 'rollback': True}
    # Reduced parser repro eliminates END IF/block/grant/table ambiguity.
    bad = pg.result("do $$ begin if 1 >= case when true then 4 else 3 end then null; end if; end $$;")
    assert bad.returncode and '42601' in bad.stderr
    pg.sql("do $$ begin if 1 >= (case when true then 4 else 3 end) then null; end if; end $$;")
    gates['minimal_case_repro'] = {'unparenthesized': '42601', 'parenthesized': 'compiled'}
    # Missing prerequisite guard must fail without adding fields.
    pg.sql('drop function v3.materialize_session_activity_if_absent(uuid,uuid,jsonb,jsonb);')
    missing = pg.result(NEW.read_text())
    assert missing.returncode and '55000' in missing.stderr
    pg.reset()
    pg.sql(NEW.read_text())
    gates['compile'] = True
    again = pg.result(NEW.read_text())
    assert again.returncode and '55000' in again.stderr
    gates['preconditions'] = {'missing_prerequisite': '55000', 'already_applied': '55000'}
    functions = pg.data("""select jsonb_agg(jsonb_build_object('name',p.proname,
 'arguments',pg_get_function_arguments(p.oid),'return',pg_get_function_result(p.oid),
 'invoker',not p.prosecdef,'search_path',p.proconfig,
 'anon',has_function_privilege('anon',p.oid,'execute'),
 'authenticated',has_function_privilege('authenticated',p.oid,'execute'),
 'service',has_function_privilege('service_role',p.oid,'execute')) order by p.proname)
 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='v3'
 and p.proname in ('claim_leased_content_work','recover_expired_content_work',
 'admit_video_content_work','record_content_work_failure','fail_claimed_content_work');""")
    assert len(functions) == 5
    for fn in functions:
        assert fn['invoker'] and fn['search_path'] == ['search_path=""']
        assert not fn['anon'] and not fn['authenticated']
        assert fn['service'] == (fn['name'] != 'fail_claimed_content_work')
    gates['function_catalog'] = functions
    gates['constraints_indexes'] = pg.data("""select jsonb_build_object(
 'constraints',(select jsonb_agg(jsonb_build_object('name',conname,'definition',pg_get_constraintdef(oid))) from pg_constraint where conrelid='v3.video_work_intents'::regclass),
 'indexes',(select jsonb_agg(jsonb_build_object('name',indexname,'definition',indexdef)) from pg_indexes where schemaname='v3' and tablename='video_work_intents'),
 'rls',(select relrowsecurity from pg_class where oid='v3.video_work_intents'::regclass));""")
    assert gates['constraints_indexes']['rls']
    gates['claims'] = []
    for stage, budget in [('transcript', 4), ('learning_preparation', 3)]:
        for epoch in [0, budget - 1, budget]:
            video, intent = fixture(pg, stage, epoch)
            owner = claim(pg, intent)
            if epoch < budget:
                assert owner['claim_epoch'] == epoch + 1 and owner['claim_token'] and owner['state'] == 'running'
                assert claim(pg, intent) is None
            else:
                assert owner is None and row(pg, intent)['state'] == 'failed'
                assert row(pg, intent)['claim_epoch'] == budget
                assert claim(pg, intent) is None
            gates['claims'].append({'stage': stage, 'epoch_before': epoch, 'epoch_after': row(pg,intent)['claim_epoch'], 'state': row(pg,intent)['state']})
        for state in ['pending','dispatched']:
            _, intent = fixture(pg, stage, state=state, due=3600)
            assert claim(pg,intent) is None and row(pg,intent)['claim_epoch'] == 0
            # Isolated fixture eligibility setup, NOT hosted/time-based Beat proof.
            pg.sql(f"update v3.video_work_intents set next_retry_at=clock_timestamp()-interval '1 second',next_dispatch_at=clock_timestamp()-interval '1 second' where id='{intent}';")
            assert claim(pg,intent)['claim_epoch'] == 1
        for state in ['completed','failed']:
            _, intent = fixture(pg,stage,state=state)
            assert claim(pg,intent) is None
    gates['retry_due_both_states_and_terminal'] = True
    _, intent = fixture(pg)
    barrier = threading.Barrier(2)
    def concurrent_claim(_):
        barrier.wait(timeout=10)
        return pg.scalar('begin; ' + claim_sql(intent) +
            'do $$ begin perform pg_sleep(0.5); end $$; commit;')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(concurrent_claim,range(2)))
    assert sum(bool(x) for x in results) == 1 and row(pg,intent)['claim_epoch'] == 1
    gates['claim_race'] = {'connections': 2, 'winners': 1, 'epoch': 1,
        'intent_id': intent, 'transaction_lock_hold_seconds': 0.5}
    # Execute failure policy body (deferred SQL planning), backoff and stale fencing.
    owner = json.loads(next(x for x in results if x))
    assert pg.scalar(failure_sql(owner)) == 'pending'
    current = row(pg,intent)
    assert current['generation'] == 1 and current['claim_epoch'] == 1 and not current['claim_token']
    assert pg.scalar(f"select extract(epoch from next_retry_at-last_error_at)::integer from v3.video_work_intents where id='{intent}';") == '60'
    assert claim(pg,intent) is None
    stale = pg.result(failure_sql(owner))
    assert stale.returncode and 'DL001' in stale.stderr
    gates['failure_schedule_fencing'] = {'same_generation': True, 'delay_seconds': 60, 'stale': 'DL001'}
    for stage, budget in [('transcript',4),('learning_preparation',3)]:
        _, exhausted = fixture(pg,stage,budget-1)
        owner = claim(pg,exhausted)
        assert pg.scalar(failure_sql(owner)) == 'failed'
        assert row(pg,exhausted)['claim_epoch'] == budget
        _, permanent = fixture(pg,stage)
        assert pg.scalar(failure_sql(claim(pg,permanent),'permanent','validation_failed',False)) == 'failed'
        _, unknown = fixture(pg,stage)
        assert pg.scalar(failure_sql(claim(pg,unknown),'unknown','unknown_failure',True)) == 'failed'
    gates['failure_body_both_stages'] = True
    # Recovery exhausted branch and nonterminal branch both execute real SQL.
    pg.sql('truncate v3.video_work_intents, v3.learner_videos, v3.videos cascade;')
    for stage,budget in [('transcript',4),('learning_preparation',3)]:
        for epoch in [0,budget-1]:
            _, recovery = fixture(pg,stage,epoch)
            pg.scalar(claim_sql(recovery,lease=1))
            time.sleep(1.1)  # Natural isolated lease expiry; no invalid timestamp reset.
            assert pg.scalar('set role service_role; select v3.recover_expired_content_work(50);') == '1'
            assert row(pg,recovery)['state'] == ('failed' if epoch == budget-1 else 'pending')
    gates['recovery_body_both_stages'] = True
    # Admission cap: actual independent transactions and lock overlap, not Python count.
    pg.sql('truncate v3.video_work_intents, v3.learner_videos, v3.videos cascade;')
    learner = str(uuid4())
    def video():
        identity = str(uuid4())
        pg.sql(f"insert into v3.videos(id) values('{identity}');")
        return identity
    def admit(identity):
        return pg.result(f"set role service_role; select v3.admit_video_content_work('{learner}','{identity}','import',null);")
    identities = [video() for _ in range(51)]
    for identity in identities[:49]:
        value = admit(identity)
        assert value.returncode == 0 and json.loads(value.stdout)['command_status'] == 'accepted'
    barrier = threading.Barrier(2)
    def concurrent_admit(identity):
        barrier.wait(timeout=10)
        return pg.result(f"begin; set role service_role; select v3.admit_video_content_work('{learner}','{identity}','import',null);"
            'do $$ begin perform pg_sleep(0.5); end $$; commit;')
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(concurrent_admit,identities[49:]))
    assert sorted(x.returncode for x in result) == [0,3]
    loser = next(i for i,r in zip(identities[49:],result) if r.returncode)
    assert 'DL002' in next(r.stderr for r in result if r.returncode)
    assert pg.scalar("select count(*) from v3.video_work_intents where state in ('pending','dispatched','running');") == '50'
    assert pg.scalar(f"select count(*) from v3.learner_videos where video_id='{loser}';") == '0'
    assert pg.scalar(f"select count(*) from v3.video_work_intents where video_id='{loser}';") == '0'
    assert admit(identities[0]).returncode == 0
    pg.sql(f"update v3.video_work_intents set state='completed',completed_at=clock_timestamp() where video_id='{identities[0]}';")
    assert admit(loser).returncode == 0
    gates['admission_cap'] = {'below_cap': 49, 'race_winners':1, 'race_rejections':1, 'sqlstate':'DL002',
        'maximum_active':50, 'rejected_membership_and_intent':0, 'reuse_at_cap':True,
        'terminal_releases_capacity':True, 'rejected_video_id':loser, 'transaction_lock_hold_seconds':0.5}
    denied = pg.result("set role service_role; select v3.fail_claimed_content_work(null,null,0,'processing_failed',false,null);")
    assert denied.returncode and '42501' in denied.stderr
    for role in ['anon','authenticated']:
        denied = pg.result(f"set role {role}; select v3.record_content_work_failure(null,null,0,'unknown','unknown_failure',true);")
        assert denied.returncode and '42501' in denied.stderr
    gates['actual_local_role_denials'] = True
    evidence['verdict'] = 'READY FOR HOSTED RE-APPLY'
    output.write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps({'verdict':evidence['verdict'],'gates':len(gates),'evidence':str(output)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime',required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'docs/architecture/backend/content-retry-corrective-postgres-v6b2e.json')
    options = parser.parse_args()
    run(options.runtime, options.output)
