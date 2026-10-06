import hashlib
import inspect
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import pytest
from scripts.content.qualification import qualification_runtime_v6b2fc3 as runtime
from scripts.content.qualification import diagnostics_v6b2fh2 as diag
from scripts.content.qualification.phase2_semantics_v6b2fh import wait_for


@pytest.fixture
def run(tmp_path,monkeypatch):
    monkeypatch.setattr(runtime,'PRIVATE',tmp_path/'runs')
    monkeypatch.setattr(socket.socket,'connect',lambda *a,**k:(_ for _ in ()).throw(AssertionError('Offline test attempted network')))
    return runtime.Run.create()


def test_artifact_integrity_and_explicit_truncation(run):
    receipt=run.capture_diagnostic('worst','timeout',{'logs':['x'*100000]*1000,'intents':[{'id':str(i)} for i in range(100)]})
    raw=(run.directory/receipt['artifact_path']).read_bytes()
    assert len(raw)==receipt['byte_size']<=diag.ARTIFACT_BYTES
    assert hashlib.sha256(raw).hexdigest()==receipt['sha256']
    body=json.loads(raw);assert body['truncation']['truncated']
    assert any(t['original_count']==1000 and t['captured_count']==16 for t in body['truncation']['truncations'])
    assert diag.inventory(run)[-1]['status']=='COMPLETE'
    assert 'x'*100 not in (run.directory/'journal.jsonl').read_text()


def test_recursive_journal_bodies_and_cycles_cannot_amplify(run):
    previous={'run_id':'old','event':'WAIT_OBSERVATION','timestamp':'then','observations':{'huge':'q'*500000}}
    cyc={};cyc['self']=cyc
    for i in range(100):
        receipt=run.capture_diagnostic('recursion','observation',{'context':[previous]*100,'cycle':cyc})
        document=json.loads((run.directory/receipt['artifact_path']).read_text())
        assert receipt['byte_size']<8192
        assert 'huge' not in json.dumps(document)
        previous={'run_id':'current','event':'DIAGNOSTIC_CAPTURED','observations':document}
    assert max(len(line) for line in (run.directory/'journal.jsonl').read_bytes().splitlines())<runtime.EVENT_BYTES


def test_generic_large_checkpoint_and_cleanup_are_externalized(run):
    for kind in ['checkpoint','cleanup_audit','health_snapshot','exception_snapshot']:
        row=run.event(kind,component='controller',observations={'rows':[{'id':i,'padding':'x'*2000} for i in range(100)]})
        assert 'diagnostic_artifact' in row['observations']
        assert len(json.dumps(row).encode())<runtime.EVENT_BYTES
    assert len(diag.inventory(run))==4


def test_timeout_diagnostic_has_authoritative_state_not_prior_bodies(run):
    clock=[0.0]
    state={'postgres':{'id':'I','state':'pending','generation':1,'claim_epoch':1,'next_retry_at':'future'},
        'queue':{'queued':0,'unacked':0},'process_health':{'worker':True},'fault_adapter':{'released':False},
        'semantic_context':run.recent_context()}
    with pytest.raises(RuntimeError,match='Scenario deadline'):
        wait_for(run,lambda:False,'expected claim',diagnose=lambda:state,timeout=1,
            clock=lambda:clock[0],sleep=lambda t:clock.__setitem__(0,clock[0]+t))
    event=run.events()[-1];assert event['event']=='WAIT_TIMEOUT'
    document=json.loads((run.directory/event['observations']['diagnostic_artifact']['artifact_path']).read_text())
    assert document['payload']['postgres']['claim_epoch']==1
    assert document['payload']['fault_adapter']['released'] is False
    assert all('observations' not in row for row in document['payload']['semantic_context'])


@pytest.mark.parametrize('failure',['collector','artifact','secret'])
def test_diagnostic_failure_records_one_minimal_fallback_and_stops(run,monkeypatch,failure):
    calls=[]
    def collect():
        calls.append(1)
        if failure=='collector':raise OSError('sensitive diagnostic message')
        return {'api_key':'sensitive'} if failure=='secret' else {'state':'pending'}
    if failure=='artifact':monkeypatch.setattr(diag,'atomic_json',lambda *a,**k:(_ for _ in ()).throw(OSError('raw error')))
    with pytest.raises(diag.DiagnosticCaptureError):wait_for(run,lambda:False,'offline fail',diagnose=collect,timeout=1)
    failures=[e for e in run.events() if e.get('event')=='DIAGNOSTIC_CAPTURE_FAILED']
    assert len(calls)==len(failures)==1
    assert 'sensitive' not in (run.directory/'journal.jsonl').read_text()
    run.checkpoint('cleanup','CLEANED',observations={'residue':0})


def test_warning_suppresses_only_optional_events_and_reserves_lifecycle(run,monkeypatch):
    monkeypatch.setattr(runtime,'JOURNAL_WARNING',4096)
    for i in range(200):run.event('WAIT_OBSERVATION',component='controller',observations={'count':i})
    run.checkpoint('cleanup','CLEANED',observations={'deleted':3,'not_found':0,'queued':0,'unacked':0,'owned_processes':0})
    events=run.events()
    assert len([e for e in events if e.get('event')=='JOURNAL_SIZE_WARNING'])==1
    assert events[-1]['status']=='CLEANED'
    assert len(events)<30 and (run.directory/'journal.jsonl').stat().st_size<runtime.JOURNAL_CAP


def test_preappend_hard_cap_cannot_overshoot_and_checkpoint_fails_closed(run,monkeypatch):
    monkeypatch.setattr(runtime,'JOURNAL_WARNING',4096);monkeypatch.setattr(runtime,'JOURNAL_CAP',8192)
    for i in range(100):run.event('critical_fault',component='controller',observations={'count':i})
    assert (run.directory/'journal.jsonl').stat().st_size<=8192
    assert json.loads((run.directory/'journal-capacity.json').read_text())['event']=='JOURNAL_HARD_LIMIT'
    with pytest.raises(runtime.JournalCapacityError):run.checkpoint('must not pass','PASS')
    runtime.stop_owned(run)  # no dependency on an appendable journal


def test_torn_final_recovery_preserves_prefix_and_interior_corruption_fails_closed(run):
    with (run.directory/'journal.jsonl').open('ab') as stream:stream.write(b'{"incomplete":')
    before=(run.directory/'journal.jsonl').read_bytes()
    restored=runtime.Run(run.directory)
    assert restored.events()[-1]['incomplete_final']
    restored.checkpoint('restart','RECOVERY_STARTED')
    assert (run.directory/'journal.jsonl').read_bytes().startswith(before)
    assert any(e.get('recovered') for e in restored.events() if e.get('event')=='torn_record')
    assert runtime.reconcile(restored,{'reachable':True,'pending':True,'owned_services_alive':True})=='SAFELY_RESUMABLE'
    with (run.directory/'journal.jsonl').open('ab') as stream:stream.write(b'not-json\n')
    restored.event('next',component='controller')
    assert runtime.reconcile(restored,{'reachable':True,'pending':True,'owned_services_alive':True})=='EVIDENCE_INVALIDATED'


@pytest.mark.skipif(os.getenv('RUN_HARNESS_STRESS')!='1',
    reason='wall-clock harness stress is opt-in (RUN_HARNESS_STRESS=1); budget bounds are covered above/below')
def test_offline_stress_beyond_remaining_gate_volume(run):
    started=time.monotonic()
    for i in range(4000):
        run.checkpoint('stress','PRECONDITION_VERIFIED',intent_uuid='offline-intent',claim_epoch=i)
        run.event('FAULT_OBSERVED',component='controller',observations={'iteration':i})
        run.event('WAIT_OBSERVATION',component='controller',observations={'iteration':i})
        run.event('cleanup_count',component='controller',observations={'targeted':7,'deleted':0,'residue':7})
        if i%20==0 and run.diagnostics_enabled():
            run.capture_diagnostic('stress','timeout/cleanup',{'logs':['x'*100000]*1000,
                'intents':[{'id':str(k),'state':'pending'} for k in range(100)]})
    run.checkpoint('stress cleanup','CLEANED',observations={'residue':0})
    events=run.events();files=list((run.directory/'diagnostics').glob('*.json'))
    assert len(events)>10000
    assert (run.directory/'journal.jsonl').stat().st_size<=runtime.JOURNAL_CAP
    assert all(p.stat().st_size<=diag.ARTIFACT_BYTES for p in files)
    assert sum(p.stat().st_size for p in files)<=diag.ARTIFACT_TOTAL_BYTES
    assert all(len(line)+1<=runtime.EVENT_BYTES for line in (run.directory/'journal.jsonl').read_bytes().splitlines())
    assert events[-1]['status']=='CLEANED' and runtime.Run(run.directory).manifest==run.manifest
    assert time.monotonic()-started<120
    print(json.dumps({'stress':'PASS','generated_iterations':4000,'journal_events':len(events),
        'journal_bytes':(run.directory/'journal.jsonl').stat().st_size,
        'largest_record_bytes':max(len(line)+1 for line in (run.directory/'journal.jsonl').read_bytes().splitlines()),
        'artifact_count':len(files),'artifact_bytes':sum(p.stat().st_size for p in files),
        'largest_artifact_bytes':max(p.stat().st_size for p in files),'elapsed_seconds':round(time.monotonic()-started,2)}))


def test_worst_case_artifact_budget_is_bounded_and_explicit(run,monkeypatch):
    monkeypatch.setattr(diag,'ARTIFACT_TOTAL_BYTES',64*1024)
    results=[run.capture_diagnostic('worst','cleanup inspection',{'logs':['x'*100000]*1000,
        'owned_intents':[{'id':i,'state':'pending'} for i in range(1000)]}) for _ in range(30)]
    assert any(r.get('status')=='OMITTED_BUDGET' for r in results)
    assert sum(p.stat().st_size for p in (run.directory/'diagnostics').glob('*'))<=64*1024
    assert any(e.get('event')=='DIAGNOSTIC_BUDGET_EXHAUSTED' for e in run.events())
    run.checkpoint('worst cleanup','CLEANED',observations={'residue':0})
    print(json.dumps({'worst_case':'PASS','captures':30,'budget_bytes':64*1024,
        'artifact_bytes':sum(p.stat().st_size for p in (run.directory/'diagnostics').glob('*')),
        'omitted_explicitly':sum(r.get('status')=='OMITTED_BUDGET' for r in results)}))


@pytest.mark.skipif(sys.platform!='linux',reason='Real SIGKILL diagnostic crash qualification requires Linux')
def test_real_controller_sigkill_during_artifact_capture_then_resume_cleanup(run):
    script="""import sys,time
from pathlib import Path
from scripts.content.qualification import qualification_runtime_v6b2fc3 as rt
rt.PRIVATE=Path(sys.argv[1]).parent
r=rt.Run(Path(sys.argv[1]))
def pause(partial):
    while True:time.sleep(.1)
r.capture_diagnostic('crash','incomplete artifact',{'postgres':{'state':'pending'}},before_commit=pause)
"""
    before=(run.directory/'journal.jsonl').read_bytes()
    child=subprocess.Popen([sys.executable,'-c',script,str(run.directory)],cwd=runtime.ROOT,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    owner=runtime.identity(child.pid);run.own('process',child.pid,component='controller',identity=owner)
    try:
        end=time.monotonic()+10
        while not list((run.directory/'diagnostics').glob('*.partial')) and time.monotonic()<end:
            assert child.poll() is None;time.sleep(.01)
        assert list((run.directory/'diagnostics').glob('*.partial'))
        assert runtime.same_process(owner)
        os.kill(child.pid,signal.SIGKILL);assert child.wait(timeout=5)==-signal.SIGKILL
        restored=runtime.Run(run.directory)
        assert (run.directory/'journal.jsonl').read_bytes().startswith(before)
        assert not any(e.get('event')=='torn_record' for e in restored.events())
        assert any(e['status']=='INCOMPLETE_IGNORED' for e in diag.inventory(restored))
        assert runtime.reconcile(restored,{'reachable':True,'pending':True,'owned_services_alive':False})=='CLEANUP_AND_RESTART_SCENARIO'
        runtime.stop_owned(restored)
        restored.checkpoint('crash cleanup','CLEANED',observations={'owned_processes':0})
        assert restored.events()[-1]['status']=='CLEANED'
        print(json.dumps({'crash':'PASS','signal':'SIGKILL','child_returncode':child.returncode,
            'previous_prefix_preserved':True,'incomplete_artifact_ignored':True,'cleanup_checkpoint':'CLEANED'}))
    finally:
        if child.poll() is None:child.kill();child.wait(timeout=5)


def test_all_call_sites_no_recursive_capture_and_targeted_skips_f11():
    from scripts.content.qualification import certify_phase2_v6b2f as proof
    source=inspect.getsource(proof)
    assert "[e for e in run.events() if e.get('event','').isupper()]" not in source
    assert 'run.recent_context()' in source
    assert 'broker' not in proof.TARGETED_CASES
    assert 'Scenario deadline' in inspect.getsource(wait_for)
    assert "observations={'expected_predicate':expected,'last_observed_state':diagnostic()" not in inspect.getsource(wait_for)


def test_bounded_owned_log_tails_and_foreign_log_refused(run,tmp_path):
    log=run.directory/'worker.stderr.log';log.write_text(('x'*1000+'\n')*100)
    run.event('process_started',component='worker',stderr=str(log))
    foreign=tmp_path/'foreign.log';foreign.write_text('must not capture')
    run.event('process_started',component='foreign',stderr=str(foreign))
    context=diag.log_tails(run)
    assert len(context['logs'])==1 and context['logs'][0]['truncated']
    assert context['logs'][0]['captured_bytes']<=4096
    assert 'must not capture' not in json.dumps(context)


def test_committed_but_unreferenced_artifact_is_not_promoted(run,monkeypatch):
    original=run.event
    def die_before_receipt(event,**kwargs):
        if event=='DIAGNOSTIC_CAPTURED':raise OSError('injected receipt failure')
        return original(event,**kwargs)
    monkeypatch.setattr(run,'event',die_before_receipt)
    with pytest.raises(diag.DiagnosticCaptureError):run.capture_diagnostic('orphan','timeout',{'state':'pending'})
    assert any(r['status']=='UNREFERENCED_COMPLETE' for r in diag.inventory(run))


@pytest.mark.skipif(sys.platform!='linux',reason='Concurrent actual Linux process journal writers')
def test_concurrent_process_appends_remain_complete_and_ordered(run):
    script="""import sys
from pathlib import Path
from scripts.content.qualification import qualification_runtime_v6b2fc3 as rt
rt.PRIVATE=Path(sys.argv[1]).parent
r=rt.Run(sys.argv[1])
for i in range(200):r.event('concurrent_append',component=sys.argv[2],observations={'index':i})
"""
    children=[subprocess.Popen([sys.executable,'-c',script,str(run.directory),str(i)],cwd=runtime.ROOT,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for i in range(2)]
    try:
        assert all(child.wait(timeout=15)==0 for child in children)
        events=run.events();rows=[e for e in events if e.get('event')=='concurrent_append']
        assert len(rows)==len({e['event_id'] for e in rows})==400
        assert not any(e.get('event')=='torn_record' for e in events)
        for component in ['0','1']:
            assert [e['observations']['index'] for e in rows if e['component']==component]==list(range(200))
    finally:
        for child in children:
            if child.poll() is None:child.kill();child.wait(timeout=5)
