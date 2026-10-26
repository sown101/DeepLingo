"""Certification-only journal/process observer. No business repair or supervisor restart.

Uses a Windows-backed run directory, never /tmp. A per-component monitor waits
for its own child and preserves waitpid provenance even if controller is killed.
"""
from contextlib import contextmanager
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[3]
PRIVATE=ROOT/'.qualification_runs'
STATES={'CREATED','PRECONDITION_VERIFIED','FAULT_ARMED','FAULT_OBSERVED',
        'RECOVERY_STARTED','RECOVERY_VERIFIED','TERMINAL_VERIFIED','CLEANED','PASS'}
FIELDS={'run_id','scenario_id','step','timestamp','component','pid','ppid','event',
        'fixture_ids','intent_uuid','generation','claim_epoch','expected_next_step','status',
        'identity','exit_code','signal','expected','stdout','stderr','resource_kind','resource_id',
        'observations','error_type','start_time','exit_time','command_sha256','bytes_dropped','event_id'}
JOURNAL_CAP=10*1024*1024
JOURNAL_WARNING=6*1024*1024
EVENT_BYTES=4096
INLINE_OBSERVATION_BYTES=1024
NONESSENTIAL={'WAIT_OBSERVATION','health_snapshot','evidence_checkpoint'}


class JournalCapacityError(RuntimeError):pass


def now(): return datetime.now(UTC).isoformat()


def redact(text):
    text=re.sub(r'(?i)(https?://|rediss?://)([^\s/@]+:[^\s/@]+)@',r'\1[REDACTED]@',text)
    text=re.sub(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+','[REDACTED_JWT]',text)
    return re.sub(r'(?i)(authorization|api[_-]?key|password|secret|claim_token)\s*[:=]\s*\S+',r'\1=[REDACTED]',text)


@contextmanager
def locked(path):
    stream=path.open('a+b')
    if os.name=='nt':
        import msvcrt
        if stream.tell()==0: stream.write(b'0');stream.flush()
        stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_LOCK,1)
    else:
        import fcntl
        fcntl.flock(stream,fcntl.LOCK_EX)
    try: yield
    finally:
        if os.name=='nt': stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
        else: fcntl.flock(stream,fcntl.LOCK_UN)
        stream.close()


class Run:
    def __init__(self,directory):
        self.directory=Path(directory).resolve()
        if self.directory.parent!=PRIVATE.resolve(): raise ValueError('Exact private run root required')
        self.manifest=json.loads((self.directory/'manifest.json').read_text())
        if self.manifest['run_id']!=self.directory.name: raise ValueError('Manifest mismatch')

    @classmethod
    def create(cls, *, scope='local-only'):
        if scope not in {'local-only','authorized-development'}: raise ValueError('Invalid scope')
        PRIVATE.mkdir(exist_ok=True)
        directory=PRIVATE/str(uuid4());directory.mkdir(mode=0o700)
        manifest={'run_id':directory.name,'scope':scope,'created_at':now(),'owned_resources_only':True}
        with (directory/'manifest.json').open('x',encoding='utf-8') as stream:
            json.dump(manifest,stream);stream.flush();os.fsync(stream.fileno())
        run=cls(directory);run.event('manifest_created',component='controller',status='CREATED')
        return run

    def event(self,event, *, component,scenario_id='runtime',step='observe',status='OBSERVED',**data):
        row={'run_id':self.manifest['run_id'],'scenario_id':scenario_id,'step':step,'timestamp':now(),
             'component':component,'pid':os.getpid(),'ppid':os.getppid(),'event':event,
             'fixture_ids':[],'intent_uuid':None,'generation':None,'claim_epoch':None,
             'expected_next_step':'inspect authoritative state','status':status,'event_id':str(uuid4()),**data}
        if set(row)-FIELDS: raise ValueError('Journal field not allowlisted')
        def check(value):
            if isinstance(value,dict):
                if set(value)&{'password','authorization','api_key','claim_token','jwt','service_role_key','raw_error','response'}:
                    raise ValueError('Sensitive journal key rejected')
                for item in value.values():check(item)
            elif isinstance(value,list):
                for item in value:check(item)
        check(row)
        if event in NONESSENTIAL and not self.diagnostics_enabled():
            return {**row,'observations':{'suppressed':True},'status':'SUPPRESSED_SIZE_POLICY'}
        raw=json.dumps(row,separators=(',',':'))
        if redact(raw)!=raw: raise ValueError('Sensitive journal value rejected')
        observation=row.get('observations',{})
        if len(json.dumps(observation).encode())>INLINE_OBSERVATION_BYTES:
            from scripts.content.qualification.diagnostics_v6b2fh2 import capture
            row['observations']={'diagnostic_artifact':capture(self,scenario_id,event,observation)}
        for key,value in list(row.items()):
            if isinstance(value,str) and len(value)>512:row[key]=value[:480]+'[TRUNCATED]'
        raw=json.dumps(row,separators=(',',':')).encode()+b'\n'
        if len(raw)>EVENT_BYTES:raise ValueError('Compact journal event exceeds per-record limit')
        with locked(self.directory/'journal.lock'):
            target=self.directory/'journal.jsonl'
            size=target.stat().st_size if target.exists() else 0
            if size>=JOURNAL_WARNING and event in NONESSENTIAL:
                return {**row,'status':'SUPPRESSED_SIZE_POLICY'}
            prefix=b'';recovery=b''
            # Keep a torn final record as evidence. Separate the next append,
            # rather than overwriting or merging partial bytes after a crash.
            if target.exists() and target.stat().st_size:
                with target.open('rb') as previous:
                    previous.seek(-1,2)
                    if previous.read(1)!=b'\n':
                        prefix=b'\n'
                        tail=target.read_bytes().splitlines()[-1]
                        try:json.loads(tail)
                        except (ValueError,UnicodeDecodeError):
                            recovery=json.dumps({'run_id':self.manifest['run_id'],'event':'TORN_FINAL_RECORD_RECOVERED',
                                'event_id':str(uuid4()),'timestamp':now(),'component':component,
                                'observations':{'sha256':hashlib.sha256(tail).hexdigest()}}).encode()+b'\n'
            warning=b''
            if size<JOURNAL_WARNING<=size+len(prefix)+len(recovery)+len(raw):
                warning=json.dumps({'run_id':self.manifest['run_id'],'event':'JOURNAL_SIZE_WARNING',
                    'event_id':str(uuid4()),'timestamp':now(),'component':component,
                    'observations':{'size_bytes':size,'warning_bytes':JOURNAL_WARNING,'hard_bytes':JOURNAL_CAP,
                        'policy':'suppress optional diagnostics; reserve critical lifecycle capacity'}}).encode()+b'\n'
            if size+len(prefix)+len(recovery)+len(warning)+len(raw)>JOURNAL_CAP:
                # One small sidecar records saturation; established journal is never rewritten.
                status_path=self.directory/'journal-capacity.json'
                if not status_path.exists():
                    from scripts.content.qualification.diagnostics_v6b2fh2 import atomic_json
                    atomic_json(status_path,{'run_id':self.manifest['run_id'],'event':'JOURNAL_HARD_LIMIT',
                        'at':now(),'size_bytes':size,'attempted_event':event,'hard_bytes':JOURNAL_CAP})
                return {**row,'status':'NOT_RECORDED_CAPACITY'}
            with target.open('ab') as stream:
                stream.write(prefix+recovery+warning+raw);stream.flush();os.fsync(stream.fileno())
        return row

    def diagnostics_enabled(self):
        path=self.directory/'journal.jsonl'
        return not path.exists() or path.stat().st_size<JOURNAL_WARNING

    def recent_context(self):
        from scripts.content.qualification.diagnostics_v6b2fh2 import projection
        return projection(self.events())

    def capture_diagnostic(self,scenario,reason,payload,**options):
        from scripts.content.qualification.diagnostics_v6b2fh2 import capture
        return capture(self,scenario,reason,payload,**options)

    def events(self):
        result=[];path=self.directory/'journal.jsonl'
        if not path.exists(): return result
        lines=path.read_bytes().splitlines()
        for number,line in enumerate(lines,1):
            try: row=json.loads(line)
            except (ValueError,UnicodeDecodeError):
                recovered=False
                if number<len(lines):
                    try:
                        next_row=json.loads(lines[number])
                        recovered=next_row.get('event')=='TORN_FINAL_RECORD_RECOVERED' and next_row.get('observations',{}).get('sha256')==hashlib.sha256(line).hexdigest()
                    except (ValueError,UnicodeDecodeError):pass
                result.append({'event':'torn_record','line':number,'incomplete_final':number==len(lines),'recovered':recovered});continue
            if row.get('run_id')!=self.manifest['run_id']: raise ValueError('Foreign journal event')
            result.append(row)
        return result

    def own(self,kind,resource_id,**data):
        if kind not in {'auth_user','library','video','intent','activity','process','file'}: raise ValueError('Resource kind')
        component=data.pop('component','controller')
        self.event('resource_owned',component=component,resource_kind=kind,resource_id=str(resource_id),**data)

    def resources(self,kind):
        return [e for e in self.events() if e.get('event')=='resource_owned' and e.get('resource_kind')==kind]

    def checkpoint(self,scenario,status,**data):
        if status not in STATES: raise ValueError('Unknown checkpoint')
        row=self.event('checkpoint',component='controller',scenario_id=scenario,step=status,status=status,**data)
        if row['status']=='NOT_RECORDED_CAPACITY':raise JournalCapacityError('Checkpoint capacity exhausted; cleanup required')
        return row


def identity(pid):
    if sys.platform!='linux': return {'pid':pid,'boot_id':None,'start_ticks':None}
    path=Path(f'/proc/{pid}/stat')
    if not path.exists(): return None
    parts=path.read_text().rsplit(')',1)[1].split()
    return {'pid':pid,'ppid':int(parts[1]),'start_ticks':parts[19],
            'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'state':parts[0]}


def same_process(record):
    current=identity(record['pid'])
    return bool(current and current['state']!='Z' and all(current[k]==record[k] for k in ['pid','boot_id','start_ticks']))


def launch(run,component,command):
    if sys.platform!='linux': raise RuntimeError('Linux monitor required')
    if component not in {'controller','fastapi','worker','beat','fault','sentinel','database','redis','wsl-shell'}:
        raise ValueError('Unknown component')
    spec=run.directory/f'{component}-{uuid4()}.json'
    # Commands must be credential-free. Environment is inherited, never recorded.
    if any(redact(arg)!=arg for arg in command): raise ValueError('Secret in command')
    spec.write_text(json.dumps({'component':component,'command':command}))
    run.own('file',str(spec))
    monitor=subprocess.Popen([sys.executable,'-m',__name__,'monitor',str(run.directory),str(spec)],
        cwd=ROOT,start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    run.own('process',monitor.pid,component=component+'-monitor',identity=identity(monitor.pid))
    return monitor


def monitor(run,spec_path):
    import selectors
    spec=json.loads(spec_path.read_text());component=spec['component']
    run.own('process',os.getpid(),component=component+'-monitor',identity=identity(os.getpid()))
    paths={name:run.directory/f'{component}-{os.getpid()}.{name}.log' for name in ['stdout','stderr']}
    streams={name:path.open('ab',buffering=0) for name,path in paths.items()}
    child=subprocess.Popen(spec['command'],cwd=ROOT,start_new_session=True,stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    owner=identity(child.pid)
    run.own('process',child.pid,component=component,identity=owner)
    for path in paths.values():run.own('file',str(path))
    run.event('process_started',component=component,pid=child.pid,ppid=os.getpid(),identity=owner,
              start_time=now(),stdout=str(paths['stdout']),stderr=str(paths['stderr']),
              command_sha256=hashlib.sha256(json.dumps(spec['command']).encode()).hexdigest())
    selector=selectors.DefaultSelector()
    for name,pipe in [('stdout',child.stdout),('stderr',child.stderr)]: selector.register(pipe,selectors.EVENT_READ,name)
    written={name:0 for name in streams};dropped=0;expected=False;stop_at=None
    while selector.get_map() or child.poll() is None:
        if (run.directory/f'stop-{child.pid}').exists() and stop_at is None:
            expected=True;stop_at=time.monotonic()
            if same_process(owner):os.killpg(child.pid,signal.SIGTERM)
        if stop_at is not None and time.monotonic()-stop_at>8 and child.poll() is None and same_process(owner):
            os.killpg(child.pid,signal.SIGKILL)
        for key,_ in selector.select(.1):
            data=os.read(key.fileobj.fileno(),4096)
            if not data:selector.unregister(key.fileobj);key.fileobj.close();continue
            safe=(now()+' '+redact(data.decode(errors='replace'))).encode()
            remaining=max(0,1024*1024-written[key.data])
            if remaining:
                chunk=safe[:remaining];streams[key.data].write(chunk);os.fsync(streams[key.data].fileno());written[key.data]+=len(chunk)
            dropped+=max(0,len(safe)-remaining)
    code=child.wait()
    expected=expected or (run.directory/f'expected-exit-{child.pid}').exists()
    run.event('process_exited',component=component,pid=child.pid,ppid=os.getpid(),identity=owner,
              exit_time=now(),exit_code=code,signal=(-code if code<0 else None),expected=expected,
              stdout=str(paths['stdout']),stderr=str(paths['stderr']),bytes_dropped=dropped)
    for stream in streams.values():stream.close()
    # No automatic restart and no business-state repair.


def stop_owned(run):
    for row in run.resources('process'):
        if row['component'].endswith('-monitor'):continue
        owner=row.get('identity')
        if owner and same_process(owner):
            (run.directory/f'stop-{owner["pid"]}').touch()
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        remaining=[r for r in run.resources('process') if r.get('identity') and same_process(r['identity'])]
        if not remaining:return
        time.sleep(.1)
    raise RuntimeError('Owned processes remain; refuse broad process kill')


def reconcile(run,observations):
    """Observations from actual DB/broker/process probes, never last-line authority."""
    checkpoints=[e for e in run.events() if e.get('event')=='checkpoint']
    if any(e.get('event')=='torn_record' and not (e.get('incomplete_final') or e.get('recovered')) for e in run.events()):
        decision='EVIDENCE_INVALIDATED'
    elif not observations.get('reachable'):
        decision='EVIDENCE_INVALIDATED'  # cannot infer completion from missing infrastructure
    elif observations.get('scope_mismatch') or observations.get('unexpected_resources'):
        decision='EVIDENCE_INVALIDATED'
    elif observations.get('terminal') and observations.get('business_verified'):
        decision='ALREADY_COMPLETE'
    elif observations.get('pending') and observations.get('owned_services_alive'):
        decision='SAFELY_RESUMABLE'
    else:decision='CLEANUP_AND_RESTART_SCENARIO'
    run.event('resume_decision',component='controller',observations=observations,status=decision,
              expected_next_step='owner-scoped orchestration; no repair',
              step=checkpoints[-1]['status'] if checkpoints else 'CREATED')
    return decision


class ServiceHandle:
    """Popen-like owned SERVICE handle; monitor is a separate durable waitpid owner."""
    def __init__(self,run,monitor,record):self.run,self.monitor,self.record=run,monitor,record;self.pid=record['pid']
    def poll(self):
        row=next((e for e in reversed(self.run.events()) if e.get('event')=='process_exited' and e['pid']==self.pid),None)
        if row:return row['exit_code']
        # Cleanup must not depend on successful diagnostic/event persistence.
        if not same_process(self.record['identity']) and self.monitor.poll() is not None:
            return self.monitor.returncode if self.monitor.returncode else 1  # unavailable child receipt, not success proof
        return None
    def terminate(self):
        if same_process(self.record['identity']):(self.run.directory/f'stop-{self.pid}').touch()
    def kill(self):
        if same_process(self.record['identity']):
            if os.getpgid(self.pid)!=self.pid:raise RuntimeError('Owned service process group changed')
            os.killpg(self.pid,signal.SIGKILL)
    def wait(self,timeout=None):
        self.monitor.wait(timeout=timeout)
        return self.poll()


def launch_service(run,component,command):
    monitor=launch(run,component,command)
    end=time.monotonic()+10
    while time.monotonic()<end:
        row=next((e for e in run.events() if e.get('event')=='process_started' and e.get('ppid')==monitor.pid),None)
        if row:return ServiceHandle(run,monitor,row)
        if monitor.poll() is not None:raise RuntimeError('Diagnostic monitor exited before service start')
        time.sleep(.05)
    raise RuntimeError('Diagnostic monitor startup deadline')


if __name__=='__main__':
    if len(sys.argv)!=4 or sys.argv[1]!='monitor':raise SystemExit('Internal monitor entry only')
    monitor(Run(sys.argv[2]),Path(sys.argv[3]))
