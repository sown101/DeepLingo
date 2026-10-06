"""Offline orchestration proof: real task/dispatcher code, file-backed fake DB/transport.

No hosted clients, SQL, broker or quota. Not a PostgreSQL/Celery process proof.
"""
import inspect
import json
import socket
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
import pytest
from scripts.content.qualification import qualification_runtime_v6b2fc3 as runtime
from scripts.content.qualification.phase2_semantics_v6b2fh import (
    DueRetryFault,
    semantic_events,
    verify_failed_due,
    wait_for,
    publication_receipts,
)
from app.modules.content.domain.work_intents import VideoWorkIntent
from app.modules.content.domain.work_claims import ContentClaim
from app.modules.content.worker import tasks as worker, dispatch as dispatcher


class DurableFakeDB:
    def __init__(self,path):self.path=path
    def read(self):return json.loads(self.path.read_text())
    def write(self,data):self.path.write_text(json.dumps(data))
    def row(self):return self.read()['row']
    def clock(self):return datetime.fromisoformat(self.read()['clock'])
    def advance(self,seconds):
        data=self.read();data['clock']=(self.clock()+timedelta(seconds=seconds)).isoformat();self.write(data)
    def change(self,**fields):
        data=self.read();data['row'].update(fields);self.write(data)
    def get(self,identity):
        r=self.row();return VideoWorkIntent.from_row(r) if str(identity)==r['id'] else None
    def due(self,*,limit):
        r=self.row()
        return [self.get(r['id'])] if r['state'] in {'pending','dispatched'} and datetime.fromisoformat(r['next_dispatch_at'])<=self.clock() else []
    def record_dispatch(self,identity,*,accepted):
        assert str(identity)==self.row()['id']
        self.change(next_dispatch_at=(self.clock()+timedelta(seconds=300 if accepted else 60)).isoformat(),
            **({'state':'dispatched'} if accepted else {}))
    def recover_expired(self,*,limit):return 0
    def claim(self,identity,*,lease_seconds,**kwargs):
        r=self.row()
        if r['state'] not in {'pending','dispatched'}:return None
        if r['next_retry_at'] and datetime.fromisoformat(r['next_retry_at'])>self.clock():return None
        epoch=r['claim_epoch']+1
        self.change(state='running',claim_epoch=epoch)
        return ContentClaim(UUID(r['id']),UUID(r['video_id']),r['stage'],r['generation'],uuid4(),epoch,self.clock()+timedelta(seconds=lease_seconds))
    def record_failure(self,claim,**fields):
        assert fields['failure_class']=='transient'
        due=(self.clock()+timedelta(seconds=60)).isoformat()
        self.change(state='pending',next_retry_at=due,next_dispatch_at=due,failure_class='transient')
        return 'pending'
    def active_for_video(self,**kwargs):return None


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    monkeypatch.setattr(socket.socket,'connect',lambda *a,**k: (_ for _ in ()).throw(AssertionError('Offline test attempted network')))
    monkeypatch.setattr(runtime,'PRIVATE',tmp_path/'runs')
    run=runtime.Run.create(scope='local-only')
    store=DurableFakeDB(tmp_path/'fake-db.json');clock=datetime(2026,10,2,tzinfo=UTC)
    store.write({'clock':clock.isoformat(),'row':{'id':str(uuid4()),'video_id':str(uuid4()),'stage':'transcript',
        'generation':1,'state':'pending','claim_epoch':0,'next_retry_at':None,'next_dispatch_at':clock.isoformat()}})
    monkeypatch.setattr(worker,'supabase_service',object())
    monkeypatch.setattr(worker,'build_work_intents',lambda _:store)
    def factory(_,*,claim):
        def execute(*args,**kwargs):
            if claim.epoch==1:raise TimeoutError('offline typed transient')
            store.change(state='completed',next_retry_at=None)
            return SimpleNamespace(segments=[object()])
        return SimpleNamespace(process_video=execute)
    monkeypatch.setattr(worker,'build_content_ingestion_service',factory)
    return run,store


def scheduled(fixture):
    run,store=fixture
    result=worker.process_prepared_video_v3.run(store.row()['id'])
    assert result['status']=='retry_scheduled'
    before=store.row();assert before['claim_epoch']==1 and before['next_retry_at']
    return run,store,before


def fault(run,store,delivered):
    def transport(intent):delivered.append(str(intent.id));return 'receipt-2'
    return DueRetryFault(run,video_id=store.row()['video_id'],snapshot=lambda identity:(store.row(),store.clock()),
        publish=transport,component='worker')


def test_f11_real_reconciler_failed_send_durable_reopen_automatic_publish_and_execution(fixture,monkeypatch):
    run,store,before=scheduled(fixture);delivered=[]
    scoped=fault(run,store,delivered);scoped.arm(before)
    monkeypatch.setattr(dispatcher,'_publish',scoped)
    # Beat only schedules the reconciler. It does not execute the publisher.
    run.event('BEAT_SCHEDULER_TICK',component='beat',observations={'task':'deeplingo.reconcile_content_work_intents'})
    assert worker.reconcile_content_work_intents.run()['scanned']==0
    store.advance(60)
    first=worker.reconcile_content_work_intents.run()
    assert first=={'recovered':0,'scanned':1,'dispatched':0} and delivered==[]
    assert verify_failed_due(run,before,store.row())
    attempts=semantic_events(run,before,'INTENT_PUBLICATION_ATTEMPTED')
    assert attempts[0]['component']=='worker' and attempts[0]['observations']['stage']=='transcript'
    # Reopen both durable stores; controller/object replacement is NOT advertised
    # as actual process death (existing C3 process tests prove that boundary).
    restored=runtime.Run(run.directory);reopened=DurableFakeDB(store.path)
    replacement=fault(restored,reopened,delivered)
    assert reopened.row()['next_retry_at']==before['next_retry_at']
    replacement.release(reopened.row());monkeypatch.setattr(dispatcher,'_publish',replacement)
    assert worker.reconcile_content_work_intents.run()['scanned']==0  # dispatch backoff persists
    store.advance(60)
    assert worker.reconcile_content_work_intents.run()=={'recovered':0,'scanned':1,'dispatched':1}
    assert delivered==[before['id']] and store.row()['claim_epoch']==1
    assert store.row()['next_retry_at']==before['next_retry_at']
    assert semantic_events(restored,before,'INTENT_PUBLICATION_SUCCEEDED')
    assert worker.process_prepared_video_v3.run(before['id'])['status']=='ready'
    final=store.row()
    assert final['id']==before['id'] and final['generation']==before['generation']
    assert final['state']=='completed' and final['claim_epoch']==2
    assert [e['event'] for e in restored.events() if e['event'].startswith('FAULT_')]==['FAULT_ARMED','FAULT_TRIGGERED','FAULT_RELEASED']


def test_old_beat_marker_times_out_while_worker_semantic_marker_is_present(fixture,monkeypatch):
    run,store,before=scheduled(fixture);scoped=fault(run,store,[]);scoped.arm(before)
    monkeypatch.setattr(dispatcher,'_publish',scoped);store.advance(60)
    worker.reconcile_content_work_intents.run()
    clock=[0.0]
    with pytest.raises(RuntimeError,match='old Beat-specific marker'):
        wait_for(run,lambda:any(e['component']=='beat' for e in semantic_events(run,before,'INTENT_PUBLICATION_FAILED')),
            'old Beat-specific marker',diagnose=lambda:{'intent':store.row(),'queued':0,'process_health':'offline-owned'},timeout=1,
            clock=lambda:clock[0],sleep=lambda seconds:clock.__setitem__(0,clock[0]+seconds))
    assert semantic_events(run,before,'INTENT_PUBLICATION_FAILED')[0]['component']=='worker'
    dump=run.events()[-1]['observations']
    artifact=json.loads((run.directory/dump['diagnostic_artifact']['artifact_path']).read_text())
    assert dump['expected_predicate']=='old Beat-specific marker' and artifact['payload']['intent']['next_retry_at']


def test_fault_scope_release_and_reopened_arm_do_not_depend_on_pid(fixture,monkeypatch):
    run,store,before=scheduled(fixture);deliveries=[];scoped=fault(run,store,deliveries)
    scoped.arm(before);scoped.arm(before)
    assert len(semantic_events(run,before,'FAULT_ARMED'))==1
    with pytest.raises(AssertionError):scoped.release(before)
    other={**before,'video_id':str(uuid4())};other_intent=VideoWorkIntent.from_row(other)
    foreign=DueRetryFault(run,video_id=before['video_id'],snapshot=lambda _:(other,store.clock()),
        publish=lambda _: 'foreign-receipt',component='worker')
    assert foreign(other_intent)=='foreign-receipt'
    assert not semantic_events(run,other,'INTENT_PUBLICATION_ATTEMPTED')
    store.advance(60)
    with pytest.raises(ConnectionError):scoped(store.get(before['id']))
    assert deliveries==[]
    restored=fault(runtime.Run(run.directory),store,deliveries)
    with pytest.raises(ConnectionError):restored(store.get(before['id']))
    restored.release(store.row());assert restored(store.get(before['id']))=='receipt-2'
    assert deliveries==[before['id']]


@pytest.mark.parametrize('field,value',[('id',str(uuid4())),('generation',2),('claim_epoch',0),('next_retry_at',None)])
def test_failed_due_validator_refuses_identity_budget_schedule_changes(fixture,field,value):
    run,store,before=scheduled(fixture)
    with pytest.raises(AssertionError):verify_failed_due(run,before,{**before,field:value})


def test_timeout_predicate_exception_has_diagnostics_without_raw_error(fixture):
    run,store,_=scheduled(fixture)
    def broken():raise ValueError('sensitive body must not persist')
    with pytest.raises(ValueError):wait_for(run,broken,'DB state',diagnose=lambda:{'intent':store.row()},timeout=1)
    assert run.events()[-1]['event']=='WAIT_PREDICATE_FAILED'
    assert 'sensitive body' not in (run.directory/'journal.jsonl').read_text()


def test_f08_receipts_are_unique_and_intent_scoped():
    assert publication_receipts([{'kind':'published','intent_id':'I','task_id':'a'},
        {'kind':'published','intent_id':'I','task_id':'a'},{'kind':'published','intent_id':'other','task_id':'b'}],'I')=={'a'}


def test_torn_fault_journal_cannot_release_or_rearm(fixture):
    run,store,before=scheduled(fixture);scoped=fault(run,store,[]);scoped.arm(before)
    with (run.directory/'journal.jsonl').open('ab') as stream:stream.write(b'{"torn":')
    with pytest.raises(RuntimeError,match='Torn fault journal'):scoped.arm(before)
    with pytest.raises(RuntimeError,match='Torn fault journal'):scoped.release(before)


def test_resume_plan_is_offline_and_keeps_pass_scenarios_out_of_execution_list():
    from scripts.content.qualification import plan_phase2_resume_v6b2fh as planner
    source=inspect.getsource(planner)
    assert "'--local-only'" in source
    assert 'hosted.guard(' not in source and '.rpc(' not in source and '.apply_async(' not in source
    assert "'F03','F04','F05','F06','F13','F14','F16','S04'" in source
    assert 'do not run original all-gates outer command' in source
    assert "confirmed>=expected" in source


def test_corrected_actor_installs_real_publisher_wrapper_after_legacy_adapter():
    from scripts.content.qualification import certify_phase2_v6b2f as proof
    source=inspect.getsource(proof.actor)
    assert 'inherited_install()' in source and 'dispatcher._publish=semantic_publish' in source
    assert "component='worker'" in source
    assert 'due-broker-failed' not in source
    assert "mode=='beat' and case=='broker'" not in source
    assert "row['claim_epoch']==data['epoch']==2" in source  # enriched legacy death event
    controller=inspect.getsource(proof.proof)
    assert 'verify_failed_due(run,original,current)' in controller
    assert 'C4 post-recovery duplicate executed' in controller
    assert 'wait_for(run,predicate,label' in controller
    assert "mark('F03,F04" not in controller
    main=inspect.getsource(proof.main)
    assert 'child.wait(timeout=2460)' in main and 'r.join(timeout=5)' in main
    assert 'owned controller exit' in main


def test_actor_composition_bypasses_only_legacy_f11_fault(fixture,monkeypatch):
    from scripts.content.qualification import certify_phase2_v6b2f as proof
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    from app.platform import supabase as database
    from celery.signals import task_prerun
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    run,store,before=scheduled(fixture);store.advance(60)
    config={'phase2_sha256':proof.source_hash(),'videos':{'broker':{'id':before['video_id']},
        'ack':{'id':str(uuid4())},'death':{'id':str(uuid4())}}}
    (run.directory/'fixture.json').write_text(json.dumps(config))
    class Query:
        def schema(self,*a):return self
        def table(self,*a):return self
        def select(self,*a):return self
        def eq(self,*a):return self
        def execute(self):return SimpleNamespace(data=[store.row()])
    monkeypatch.setattr(database,'supabase_service',Query())
    monkeypatch.setattr(proof.hosted,'guard',lambda *a:None)
    monkeypatch.setattr(proof.hosted,'limits',proof.hosted.limits)
    monkeypatch.setattr(task_prerun,'connect',lambda **k:lambda callback:callback)
    monkeypatch.setattr(base,'event',lambda *a,**k:None)
    legacy=[];delivered=[]
    def inherited_install():
        def old_fault(intent):legacy.append(str(intent.id));raise ConnectionError('old adapter must be bypassed for F11')
        dispatcher._publish=old_fault
    monkeypatch.setattr(base,'install',inherited_install)
    monkeypatch.setattr(dispatcher,'_publish',lambda intent:delivered.append(str(intent.id)) or 'actual-receipt')
    monkeypatch.setattr(VideoWorkIntentRepository,'record_dispatch',VideoWorkIntentRepository.record_dispatch)
    monkeypatch.setattr(VideoWorkIntentRepository,'claim',VideoWorkIntentRepository.claim)
    control=fault(run,store,[]);control.arm(before)
    def hosted_actor(mode,path):
        assert mode=='worker'
        base.install()
        with pytest.raises(ConnectionError,match='Manifest-scoped'):dispatcher._publish(store.get(before['id']))
        assert legacy==delivered==[]
        assert verify_failed_due(run,before,store.row())
        control.release(store.row())
        assert dispatcher._publish(store.get(before['id']))=='actual-receipt'
    monkeypatch.setattr(proof.hosted,'actor',hosted_actor)
    proof.actor('worker',run.directory)
    assert delivered==[before['id']] and legacy==[]


def test_targeted_selection_cannot_repeat_retained_gate_groups():
    import ast
    from scripts.content.qualification import certify_phase2_v6b2f as proof
    assert set(proof.TARGETED_CASES)=={'prep_transient','death','permanent','unknown','healthy','claim_death'}
    tree=ast.parse(inspect.getsource(proof.proof))
    guard=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and isinstance(n.test,ast.UnaryOp)
        and isinstance(n.test.operand,ast.Name) and n.test.operand.id=='targeted')
    guarded={n.args[0].value for statement in guard.body for n in ast.walk(statement)
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='api' and isinstance(n.args[0],ast.Constant)}
    assert guarded=={'initial','network','queued','duplicate','ack','transient'}
    assert proof.TARGETED_ARTIFACT=='phase2-h2-resume-live-v6b2f.json'


def test_f03_hook_is_after_durable_claim_before_return_to_factory():
    from scripts.content.qualification import certify_phase2_v6b2f as proof
    source=inspect.getsource(proof.actor)
    start=source.index('def claim_boundary(')
    stop=source.index('VideoWorkIntentRepository.claim=claim_boundary',start)
    hook=source[start:stop]
    assert hook.index('owner=old_claim(')<hook.index("'CLAIM_BOUNDARY_FAULT'")<hook.index('threading.Event().wait(60)')<hook.index('return owner')
    assert "owner.epoch==1" in hook and "owner.stage=='transcript'" in hook
