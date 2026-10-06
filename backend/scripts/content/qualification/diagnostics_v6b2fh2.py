"""Bounded, run-owned certification artifacts. No business clients or logging service."""
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

ARTIFACT_BYTES=32*1024
ARTIFACT_TOTAL_BYTES=8*1024*1024
ARTIFACT_COUNT=4096
CONTEXT_COUNT=12
PROJECTION_KEYS=('event_id','event','timestamp','scenario_id','component','intent_uuid','generation','claim_epoch','status')


class DiagnosticCaptureError(RuntimeError):pass


def projection(events):
    """Never carry observations, artifact contents or prior diagnostic bodies."""
    return [{key:row.get(key) for key in PROJECTION_KEYS if key in row} for row in events[-CONTEXT_COUNT:]]


def bounded(value, *, redact):
    stats={'truncated':False,'original_nodes':0,'captured_nodes':0,'limits':
        {'depth':6,'items':16,'keys':24,'string_chars':512,'nodes':400},'truncations':[]}
    ancestors=set()
    def note(kind,original,captured):
        stats['truncated']=True
        if len(stats['truncations'])<24:stats['truncations'].append({'kind':kind,'original_count':original,'captured_count':captured})
    def visit(item,depth):
        stats['original_nodes']+=1
        if depth>6 or stats['captured_nodes']>=400:
            note('depth_or_node_budget',1,0);return {'omitted':True}
        stats['captured_nodes']+=1
        if isinstance(item,(dict,list,tuple)):
            if id(item) in ancestors:note('cycle',1,0);return {'cycle_omitted':True}
            original_id=id(item);ancestors.add(original_id)
            try:
                if isinstance(item,dict):
                    if set(item)&{'password','authorization','api_key','claim_token','jwt','service_role_key','raw_error','response'}:
                        raise ValueError('Sensitive diagnostic key rejected')
                    if ('event' in item and 'run_id' in item) or item.get('event') in {'WAIT_OBSERVATION','WAIT_TIMEOUT','DIAGNOSTIC_CAPTURED'}:
                        note('journal_body_projection',len(item),len(PROJECTION_KEYS))
                        item={k:item[k] for k in PROJECTION_KEYS if k in item}
                    keys=list(item)[:24]
                    if len(item)>len(keys):note('dictionary_keys',len(item),len(keys))
                    return {redact(str(k))[:128]:visit(item[k],depth+1) for k in keys}
                captured=list(item[:16])
                if len(item)>len(captured):note('list_items',len(item),len(captured))
                return [visit(v,depth+1) for v in captured]
            finally:ancestors.remove(original_id)
        if isinstance(item,str):
            safe=redact(item)
            if len(safe)>512:note('string_chars',len(safe),512)
            return safe[:512]
        if item is None or isinstance(item,(bool,int,float)):return item
        note('unsupported_type',1,0);return {'omitted_type':type(item).__name__}
    return visit(value,0),stats


def atomic_json(path,value, *, before_commit=None):
    raw=json.dumps(value,separators=(',',':'),ensure_ascii=True).encode()
    partial=path.with_suffix(path.suffix+'.partial')
    with partial.open('xb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    if before_commit:before_commit(partial)
    os.replace(partial,path)
    if os.name!='nt':
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    return raw


def capture(run,scenario,reason,payload, *, before_commit=None):
    from scripts.content.qualification.qualification_runtime_v6b2fc3 import locked, now, redact
    artifact_id=str(uuid4());relative='diagnostics/'+artifact_id+'.json'
    attempted={'artifact_id':artifact_id,'artifact_path':relative,'scenario_id':scenario[:160],
        'capture_reason':reason[:160],'created_at':now()}
    try:
        # Start is durable before a controller can die while writing the file.
        started=run.event('DIAGNOSTIC_CAPTURE_STARTED',component='controller',scenario_id=scenario,
            observations=attempted)
        if started['status']=='NOT_RECORDED_CAPACITY':raise DiagnosticCaptureError('No durable artifact-start capacity')
        safe,stats=bounded(payload,redact=redact)
        document={'metadata':attempted,'payload':safe,'truncation':stats}
        raw=json.dumps(document,separators=(',',':'),ensure_ascii=True).encode()
        if len(raw)>ARTIFACT_BYTES:
            stats['truncated']=True
            stats['truncations'].append({'kind':'encoded_bytes','original_count':len(raw),'captured_count':0})
            document['payload']={'omitted':True,'reason':'artifact_byte_limit','captured_summary':projection(run.events())}
        folder=run.directory/'diagnostics';folder.mkdir(exist_ok=True)
        with locked(run.directory/'diagnostics.lock'):
            files=list(folder.glob('*.json*'))
            if len(files)>=ARTIFACT_COUNT or sum(p.stat().st_size for p in files)+ARTIFACT_BYTES>ARTIFACT_TOTAL_BYTES:
                run.event('DIAGNOSTIC_BUDGET_EXHAUSTED',component='controller',scenario_id=scenario,
                    observations={'artifact_attempted':relative,'artifact_count':len(files),'truncated':True})
                return {'status':'OMITTED_BUDGET','artifact_path':relative}
            raw=atomic_json(run.directory/relative,document,before_commit=before_commit)
        assert len(raw)<=ARTIFACT_BYTES
        receipt={**attempted,'byte_size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
            'truncated':stats['truncated']}
        run.event('DIAGNOSTIC_CAPTURED',component='controller',scenario_id=scenario,observations=receipt)
        return receipt
    except Exception as exc:
        run.event('DIAGNOSTIC_CAPTURE_FAILED',component='controller',scenario_id=scenario,
            observations={'error_type':type(exc).__name__,'artifact_attempted':relative})
        raise DiagnosticCaptureError('Diagnostic capture failed: '+type(exc).__name__) from None


def inventory(run):
    """Partial files remain owned evidence; never pretend a partial is committed."""
    result=[]
    events=run.events()
    referenced={e.get('observations',{}).get('artifact_id') for e in events if e.get('event')=='DIAGNOSTIC_CAPTURED'}
    for row in events:
        if row.get('event') not in {'DIAGNOSTIC_CAPTURE_STARTED','DIAGNOSTIC_CAPTURED'}:continue
        meta=row.get('observations',{});relative=meta.get('artifact_path')
        if not relative:continue
        path=(run.directory/relative).resolve()
        if path.parent!=(run.directory/'diagnostics').resolve():raise ValueError('Foreign diagnostic path')
        if row['event']=='DIAGNOSTIC_CAPTURED':
            raw=path.read_bytes()
            assert len(raw)==meta['byte_size'] and hashlib.sha256(raw).hexdigest()==meta['sha256']
            result.append({'artifact_id':meta['artifact_id'],'status':'COMPLETE'})
        elif path.with_suffix(path.suffix+'.partial').exists():
            result.append({'artifact_id':meta['artifact_id'],'status':'INCOMPLETE_IGNORED'})
        elif meta['artifact_id'] not in referenced:
            result.append({'artifact_id':meta['artifact_id'],'status':'UNREFERENCED_COMPLETE' if path.exists() else 'NOT_COMMITTED'})
    return result


def log_tails(run):
    """Read only manifest-recorded local stderr, bounded before deserialization."""
    candidates={}
    for row in run.events():
        if row.get('event')=='process_started' and row.get('stderr'):
            candidates[row['component']]=row['stderr']
    result=[]
    for component,name in list(candidates.items())[-3:]:
        path=Path(name).resolve()
        if path.parent!=run.directory or not path.is_file():continue
        size=path.stat().st_size
        with path.open('rb') as stream:
            stream.seek(max(0,size-4096));raw=stream.read(4096)
        lines=raw.decode(errors='replace').splitlines()
        result.append({'component':component,'path':path.name,'lines':lines[-12:],
            'original_bytes':size,'captured_bytes':len(raw),'captured_lines':min(12,len(lines)),
            'truncated':size>len(raw) or len(lines)>12})
    return {'logs':result,'original_process_count':len(candidates),'captured_process_count':len(result),
        'truncated':len(candidates)>len(result)}
