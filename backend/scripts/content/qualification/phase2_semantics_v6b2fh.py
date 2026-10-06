"""Certification-only semantic coordination. No vendor clients or business writes."""
from datetime import datetime
import time
from scripts.content.qualification.qualification_runtime_v6b2fc3 import locked


def intent_event(run, event, row, *, component, scenario='F11', **observations):
    return run.event(event, component=component, scenario_id=scenario,
        intent_uuid=str(row['id']), generation=row['generation'], claim_epoch=row['claim_epoch'],
        observations={'stage':row['stage'], **observations})


def semantic_events(run, row, event):
    # An in-flight append is not a crashed/torn record. Read under the same C3
    # journal lock as writers; persistent torn records still fail closed.
    with locked(run.directory/'journal.lock'):events=run.events()
    if any(e.get('event')=='torn_record' and not e.get('recovered') for e in events):raise RuntimeError('Torn fault journal requires reconciliation')
    return [e for e in events if e.get('event')==event
        and e.get('scenario_id')=='F11' and e.get('intent_uuid')==str(row['id'])
        and e.get('generation')==row['generation']
        and e.get('observations',{}).get('stage')==row['stage']]


class DueRetryFault:
    """Durable ARM/TRIGGER/RELEASE, scoped to one manifest video, epoch and stage.

    Snapshot returns a persisted row and the scanner clock. Current production
    due scanning uses application UTC; claim eligibility is checked by PostgreSQL.
    Never label the scanner clock a DB clock or fabricate dispatched/claimed state.
    A fault stays blocked until controller verifies the failure state and releases.
    """
    def __init__(self, run, *, video_id, snapshot, publish, component):
        self.run, self.video_id = run, str(video_id)
        self.snapshot, self.publish_delegate, self.component = snapshot, publish, component

    def scoped(self, row):
        return str(row['video_id'])==self.video_id and row['stage']=='transcript'

    def arm(self, row):
        assert self.scoped(row) and row['claim_epoch']==1 and row['next_retry_at']
        with locked(self.run.directory/'f11-fault.lock'):
            if not semantic_events(self.run,row,'FAULT_ARMED'):
                intent_event(self.run,'FAULT_ARMED',row,component='controller',next_retry_at=row['next_retry_at'])
                self.run.checkpoint('F11','FAULT_ARMED',observations={'intent_uuid':str(row['id']),
                    'generation':row['generation'],'stage':row['stage']})

    def release(self, row):
        assert self.scoped(row)
        with locked(self.run.directory/'f11-fault.lock'):
            assert semantic_events(self.run,row,'FAULT_TRIGGERED'), 'Release requires actual injected attempt'
            if not semantic_events(self.run,row,'FAULT_RELEASED'):
                intent_event(self.run,'FAULT_RELEASED',row,component='controller')

    def __call__(self, intent):
        row, scanner_clock = self.snapshot(intent.id)
        # Even a mistaken caller cannot affect another fixture or stage.
        if not self.scoped(row):return self.publish_delegate(intent)
        assert str(row['id'])==str(intent.id) and row['generation']==intent.generation
        due=row.get('next_retry_at')
        eligible=(row['state'] in {'pending','dispatched'} and row['claim_epoch']==1
            and due and datetime.fromisoformat(due)<=scanner_clock
            and datetime.fromisoformat(row['next_dispatch_at'])<=scanner_clock)
        intent_event(self.run,'INTENT_PUBLICATION_ATTEMPTED',row,component=self.component,
            scanner_clock=scanner_clock.isoformat())
        with locked(self.run.directory/'f11-fault.lock'):
            armed=semantic_events(self.run,row,'FAULT_ARMED')
            released=semantic_events(self.run,row,'FAULT_RELEASED')
            if eligible and armed and not released:
                intent_event(self.run,'RETRY_DUE_OBSERVED',row,component=self.component,
                    next_retry_at=due, scanner_clock=scanner_clock.isoformat())
                if not semantic_events(self.run,row,'FAULT_TRIGGERED'):
                    intent_event(self.run,'FAULT_TRIGGERED',row,component=self.component)
                intent_event(self.run,'INTENT_PUBLICATION_FAILED',row,component=self.component,
                    injected=True, next_retry_at=due, epoch_unchanged=row['claim_epoch'])
                raise ConnectionError('Manifest-scoped F11 due delivery blocked')
        try:receipt=self.publish_delegate(intent)
        except Exception as exc:
            intent_event(self.run,'INTENT_PUBLICATION_FAILED',row,component=self.component,
                injected=False,error_type=type(exc).__name__)
            raise
        intent_event(self.run,'INTENT_PUBLICATION_SUCCEEDED',row,component=self.component,task_id=str(receipt))
        return receipt


def verify_failed_due(run, before, current):
    """Business predicate AND fault timing, never a component log alone."""
    for key in ['id','video_id','stage','generation','claim_epoch','next_retry_at']:
        assert current[key]==before[key], 'Failed delivery changed retry identity/budget/schedule'
    assert current['state'] in {'pending','dispatched'}
    assert datetime.fromisoformat(current['next_retry_at'])<=datetime.fromisoformat(current['next_dispatch_at'])
    events=semantic_events(run,current,'INTENT_PUBLICATION_FAILED')
    injected=[e for e in events if e['observations'].get('injected')]
    assert injected and injected[0]['component']=='worker', 'Actual F11 owner must be Worker/reconciler'
    return True


def publication_receipts(events, intent_id):
    return {e['task_id'] for e in events if e.get('kind')=='published'
        and e.get('intent_id')==str(intent_id) and e.get('task_id')}


def wait_for(run, predicate, expected, *, diagnose, timeout, tick=.4, clock=time.monotonic, sleep=time.sleep):
    """Bounded harness wait, with last safe state even on predicate failure."""
    end=clock()+timeout
    assert timeout>0
    run.event('WAIT_STARTED',component='controller',scenario_id=expected,
        observations={'expected_predicate':expected,'timeout_seconds':timeout})
    observed_at=clock()-20
    def diagnostic():
        try:
            return run.capture_diagnostic(expected,'wait state',diagnose())
        except Exception as exc:
            from scripts.content.qualification.diagnostics_v6b2fh2 import DiagnosticCaptureError
            if not isinstance(exc,DiagnosticCaptureError):
                run.event('DIAGNOSTIC_CAPTURE_FAILED',component='controller',scenario_id=expected,
                    observations={'error_type':type(exc).__name__,'artifact_attempted':'capture not started'})
            raise DiagnosticCaptureError('Diagnostic collection failed: '+type(exc).__name__) from None
    while clock()<end:
        try:result=predicate()
        except Exception as exc:
            run.event('WAIT_PREDICATE_FAILED',component='controller',scenario_id=expected,
                observations={'expected_predicate':expected,'diagnostic_artifact':diagnostic(),'error_type':type(exc).__name__})
            raise
        if result:return result
        if clock()-observed_at>=20 and run.diagnostics_enabled():
            observed_at=clock()
            run.event('WAIT_OBSERVATION',component='controller',scenario_id=expected,
                observations={'expected_predicate':expected,'diagnostic_artifact':diagnostic()})
        sleep(min(tick,max(0,end-clock())))
    run.event('WAIT_TIMEOUT',component='controller',scenario_id=expected,
        observations={'timeout_seconds':timeout,'expected_predicate':expected,'diagnostic_artifact':diagnostic()})
    raise RuntimeError('Scenario deadline: '+expected)
