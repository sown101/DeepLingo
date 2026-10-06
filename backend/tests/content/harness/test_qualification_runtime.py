import json
from pathlib import Path
import pytest
from scripts.content.qualification import qualification_runtime_v6b2fc3 as runtime


@pytest.fixture
def run(tmp_path,monkeypatch):
    monkeypatch.setattr(runtime,'PRIVATE',tmp_path/'runs')
    return runtime.Run.create()


def test_durable_manifest_and_append_only_reopen(run):
    run.own('video','known-video')
    run.checkpoint('s1','PRECONDITION_VERIFIED')
    before=(run.directory/'journal.jsonl').read_bytes()
    restored=runtime.Run(run.directory)
    restored.checkpoint('s1','FAULT_ARMED')
    assert (run.directory/'journal.jsonl').read_bytes().startswith(before)
    assert restored.resources('video')[0]['resource_id']=='known-video'


@pytest.mark.parametrize('data',[{'observations':{'password':'secret'}},
    {'observations':{'jwt':'secret'}},{'status':'Authorization=Bearer-secret'},
    {'status':'redis://user:secret@example.test:123/0'}])
def test_sensitive_data_refused(run,data):
    with pytest.raises(ValueError):run.event('unsafe',component='controller',**data)


def test_unknown_fields_and_resource_types_fail_closed(run):
    with pytest.raises(ValueError):run.event('unsafe',component='controller',anything='prose')
    with pytest.raises(ValueError):run.own('shared_content','all-videos')
    with pytest.raises(ValueError):run.checkpoint('s','INVALID')


def test_torn_record_retained_not_blindly_followed(run):
    with (run.directory/'journal.jsonl').open('ab') as stream:stream.write(b'{"torn":')
    run.checkpoint('s','CREATED')
    assert any(e.get('event')=='torn_record' for e in run.events())
    assert runtime.reconcile(run,{'reachable':False})=='EVIDENCE_INVALIDATED'


@pytest.mark.parametrize('observation,decision',[
    ({'reachable':True,'terminal':True,'business_verified':True},'ALREADY_COMPLETE'),
    ({'reachable':True,'pending':True,'owned_services_alive':True},'SAFELY_RESUMABLE'),
    ({'reachable':True,'pending':True,'owned_services_alive':False},'CLEANUP_AND_RESTART_SCENARIO'),
    ({'reachable':True,'scope_mismatch':True},'EVIDENCE_INVALIDATED'),
    ({'reachable':True,'terminal':True},'CLEANUP_AND_RESTART_SCENARIO'),
])
def test_resume_authoritative_not_last_line(run,observation,decision):
    run.checkpoint('s','PASS')
    assert runtime.reconcile(run,observation)==decision


def test_pid_reuse_and_boot_change_cannot_authorize_kill(monkeypatch):
    old={'pid':123,'boot_id':'old','start_ticks':'12'}
    monkeypatch.setattr(runtime,'identity',lambda pid:{'pid':123,'boot_id':'new','start_ticks':'12','state':'S'})
    assert not runtime.same_process(old)
    monkeypatch.setattr(runtime,'identity',lambda pid:{'pid':123,'boot_id':'old','start_ticks':'13','state':'S'})
    assert not runtime.same_process(old)


def test_foreign_run_and_arbitrary_directory_rejected(run,tmp_path):
    with pytest.raises(ValueError):runtime.Run(tmp_path)
    with (run.directory/'journal.jsonl').open('a') as stream:stream.write(json.dumps({'run_id':'other'})+'\n')
    with pytest.raises(ValueError):run.events()


def test_redaction():
    assert 'secret' not in runtime.redact('redis://user:secret@localhost:1 api_key=secret')


def test_local_launcher_cannot_execute_hosted():
    from scripts.content.qualification import launch_runtime_wsl_v6b2fc3 as launcher
    import inspect
    source=inspect.getsource(launcher)
    assert "'--local-only'" in source
    assert 'qualify_hosted_prefork' not in source
    assert 'wsl --shutdown' not in source
