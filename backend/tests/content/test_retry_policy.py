"""Local executable policy/model and adapter tests; NOT hosted SQL/process proof."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import re

import httpx
import pytest

from app.bootstrap.worker import celery_app
from app.modules.content.domain.work_claims import ContentClaim, StaleContentClaim
from app.modules.content.domain.failures import (
    ContentFailure,
    ContentFailureClass as C,
    execution_limit,
    retry_delay,
)
from app.modules.content.application.library import LearnerLibraryError, LearnerLibraryService
from app.modules.content.application.ingestion import ContentIngestionError
from app.modules.content.domain.library import ContentProcessingFailureCode
from app.modules.content.application.store_ports import ContentWorkBackpressure
from app.modules.content.infrastructure.repositories.video_work_intents import (
    VideoWorkIntentRepository,
)
from app.modules.content.worker.failure_classification import classify_content_failure
from app.platform.llm.port import LLMProviderError, LLMProviderFailureCategory as P
from app.modules.content.application.candidate_extraction import CandidateExtractionService
from app.modules.content.worker import tasks as worker

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / 'supabase/migrations/20261001115831_content_retry_policy_v6b2e_corrective.sql'


def claim(stage='transcript', epoch=1):
    return ContentClaim(uuid4(), uuid4(), stage, 1, uuid4(), epoch,
                        datetime.now(UTC) + timedelta(seconds=2100))


@pytest.mark.parametrize('error,category,code', [
    (TimeoutError('private source'), C.TRANSIENT, 'transient_timeout'),
    (ConnectionError('private endpoint'), C.TRANSIENT, 'transient_network'),
    (LLMProviderError('secret', http_status=429), C.TRANSIENT, 'provider_rate_limit'),
    (LLMProviderError('secret', http_status=503), C.TRANSIENT, 'provider_temporary'),
    (LLMProviderError('secret', http_status=401), C.PERMANENT, 'configuration_error'),
    (LLMProviderError('secret', category=P.CONFIGURATION), C.PERMANENT, 'configuration_error'),
    (LLMProviderError('secret', category=P.SCHEMA_VIOLATION), C.PERMANENT, 'validation_failed'),
    (LLMProviderError('secret', category=P.REFUSAL), C.PERMANENT, 'validation_failed'),
    (ValueError('trusted context absent'), C.PERMANENT, 'validation_failed'),
    (RuntimeError('unexpected bug'), C.UNKNOWN, 'unknown_failure'),
    (ContentIngestionError(ContentProcessingFailureCode.VIDEO_UNAVAILABLE,
         retryable=False, status_code=422), C.PERMANENT, 'content_unavailable'),
])
def test_explicit_taxonomy_never_retains_exception_body(error, category, code):
    result = classify_content_failure(error)
    assert (result.category, result.code) == (category, code)
    assert 'secret' not in repr(result) and 'private' not in repr(result)


def test_original_typed_cause_survives_coarse_ingestion_wrapper():
    wrapped = ContentIngestionError(ContentProcessingFailureCode.PROCESSING_FAILED,
                                   retryable=True, status_code=503)
    wrapped.__cause__ = TimeoutError()
    assert classify_content_failure(wrapped).code == 'transient_timeout'
    wrapped.__cause__ = RuntimeError('not evidence of temporary failure')
    assert classify_content_failure(wrapped).category == C.UNKNOWN


def test_provider_adapter_unknown_wrapping_not_blindly_transient():
    wrapped = LLMProviderError('safe')
    wrapped.__cause__ = RuntimeError('bug')
    assert classify_content_failure(wrapped).category == C.UNKNOWN


@pytest.mark.parametrize('sqlstate,category', [('40001', C.TRANSIENT), ('PGRST003', C.TRANSIENT),
    ('42501', C.PERMANENT), ('23514', C.PERMANENT), ('PGRST202', C.PERMANENT), ('unexpected', C.UNKNOWN)])
def test_database_error_taxonomy(sqlstate, category):
    error = RuntimeError('raw details never retained')
    error.code = sqlstate
    assert classify_content_failure(error).category == category


def test_implicit_source_exception_context_is_preserved():
    from app.modules.content.application.ports import SourceProviderError
    from requests.exceptions import Timeout
    wrapper = SourceProviderError('legacy coarse transport')
    wrapper.__context__ = Timeout('secret')
    assert classify_content_failure(wrapper).code == 'transient_timeout'


def test_claim_unknown_outcome_cannot_write_failure_without_token():
    intents = Mock()
    intents.get.return_value = SimpleNamespace(stage='transcript')
    intents.claim.side_effect = TimeoutError()
    assert worker._claim(intents, uuid4(), 'transcript') is None
    intents.record_failure.assert_not_called()


@pytest.mark.parametrize('stage,delays', [('transcript', [60, 120, 240, None]),
                                       ('learning_preparation', [60, 120, None])])
def test_budget_uses_all_claim_epochs_not_celery_retry_header(stage, delays):
    failure = ContentFailure(C.TRANSIENT, 'transient_network', True)
    assert [retry_delay(stage, epoch, failure) for epoch in range(1, execution_limit(stage) + 1)] == delays
    assert retry_delay(stage, 100000, failure) is None
    assert retry_delay(stage, 1, ContentFailure(C.UNKNOWN, 'unknown_failure', True)) is None
    assert retry_delay(stage, 1, ContentFailure(C.PERMANENT, 'validation_failed')) is None


@pytest.mark.parametrize('stage', ['transcript', 'learning_preparation'])
@pytest.mark.parametrize('error,status,category', [
    (TimeoutError(), 'retry_scheduled', 'transient'),
    (ValueError(), 'failed', 'permanent'),
    (RuntimeError(), 'failed', 'unknown'),
])
def test_actual_worker_calls_new_fenced_failure_boundary(monkeypatch, stage, error, status, category):
    owner, intents = claim(stage), Mock()
    intents.get.return_value = SimpleNamespace(stage=stage)
    intents.claim.return_value = owner
    intents.record_failure.return_value = 'pending' if status == 'retry_scheduled' else 'failed'
    service = Mock()
    service.process_video.side_effect = error
    service.prepare_claimed.side_effect = error
    monkeypatch.setattr(worker, 'supabase_service', object())
    monkeypatch.setattr(worker, 'build_work_intents', lambda _: intents)
    monkeypatch.setattr(worker, 'build_content_ingestion_service', lambda *args, **kwargs: service)
    monkeypatch.setattr(worker, 'build_learning_content_preparation_service', lambda *args, **kwargs: service)
    task = worker.process_prepared_video_v3 if stage == 'transcript' else worker.prepare_video_learning_content
    with pytest.MonkeyPatch.context() as patch:
        retry = Mock(side_effect=AssertionError('Celery must not own execution budget'))
        patch.setattr(task, 'retry', retry)
        assert task.run(str(owner.intent_id))['status'] == status
        retry.assert_not_called()
    assert intents.record_failure.call_args.kwargs['failure_class'] == category
    assert intents.record_failure.call_args.args == (owner,)
    intents.fail_claim.assert_not_called()


def test_failure_commit_unknown_never_writes_unfenced_or_blind_retries():
    intents = Mock()
    intents.record_failure.side_effect = ConnectionError()
    assert worker._failure(intents, claim(), failure=ContentFailure(C.TRANSIENT, 'transient_network', True))['status'] == 'failure_reconciliation_pending'
    assert intents.record_failure.call_count == 1
    intents.fail_claim.assert_not_called()


def test_failure_record_adapter_preserves_current_claim_without_delay_authority():
    calls = []
    class RpcClient:
        def schema(self, schema):
            assert schema == 'v3'
            return self
        def rpc(self, name, payload):
            calls.append((name, payload))
            return SimpleNamespace(execute=lambda: SimpleNamespace(data='pending'))
    owner = claim()
    assert VideoWorkIntentRepository(RpcClient()).record_failure(owner,
        failure_code='provider_rate_limit', failure_class='transient', explicit_retry=True) == 'pending'
    name, payload = calls[0]
    assert name == 'record_content_work_failure'
    assert payload['p_claim_epoch'] == owner.epoch and payload['p_claim_token'] == str(owner.token)
    assert 'p_retry_delay' not in payload and 'generation' not in payload


def test_admission_pressure_maps_to_safe_http_error_and_no_publish():
    service = LearnerLibraryService(library=Mock(), videos=Mock(), transcripts=Mock(),
        ingestion=Mock(), work_intents=Mock(), dispatcher=Mock(), import_budget=Mock())
    service.work_intents.admit.side_effect = ContentWorkBackpressure()
    with pytest.raises(LearnerLibraryError) as exc:
        service._admit(user_id=uuid4(), video_id=uuid4(), action='import')
    assert (exc.value.status_code, exc.value.code) == (503, 'content_backlog_full')
    service.dispatcher.dispatch.assert_not_called()


class RetryModel:
    """Executable MODEL of budgets/due gating; no PostgreSQL proof claimed."""
    def __init__(self, stage):
        self.stage, self.epoch, self.generation = stage, 0, 1
        self.state, self.due, self.token = 'pending', 0, None
        self.failure, self.recoveries, self.effects = None, 0, 0

    def claim(self, now):
        if self.state not in {'pending', 'dispatched'} or now < self.due:
            return None
        if self.epoch >= execution_limit(self.stage):
            self.state = 'failed'
            return None
        self.epoch += 1
        self.token, self.state = uuid4(), 'running'
        return self.token

    def fail(self, token, failure, now):
        if token != self.token or self.state != 'running':
            raise StaleContentClaim()
        delay = retry_delay(self.stage, self.epoch, failure)
        self.failure, self.token = failure, None
        self.state = 'failed' if delay is None else 'pending'
        self.due = now + (delay or 0)

    def recover(self, now):
        self.recoveries += 1
        self.fail(self.token, ContentFailure(C.TRANSIENT, 'lease_lost', True), now)


@pytest.mark.parametrize('stage', ['transcript', 'learning_preparation'])
def test_transient_success_worker_loss_and_broker_loss_same_generation(stage):
    model = RetryModel(stage)
    first = model.claim(0)
    model.fail(first, ContentFailure(C.TRANSIENT, 'provider_rate_limit', True), 0)
    model.state = 'dispatched'  # Stale publish receipt cannot bypass retry eligibility.
    assert model.claim(59) is None
    # Broker unavailable while due: no claim, budget not consumed; later Beat republishes.
    assert model.epoch == 1
    second = model.claim(70)
    assert second != first and model.generation == 1
    with pytest.raises(StaleContentClaim):
        model.fail(first, ContentFailure(C.PERMANENT, 'validation_failed'), 70)
    if execution_limit(stage) > 2:
        model.recover(80)  # A worker crash consumes the SAME total execution budget.
        assert model.claim(model.due) is not None
    model.state = 'completed'; model.effects += 1
    assert model.effects == 1 and model.claim(100000) is None


@pytest.mark.parametrize('stage', ['transcript', 'learning_preparation'])
def test_exhaustion_and_repeated_worker_loss_finite(stage):
    for death in (False, True):
        model, now = RetryModel(stage), 0
        for unused in range(execution_limit(stage)):
            token = model.claim(now)
            assert token is not None
            if death:
                model.recover(now)
            else:
                model.fail(token, ContentFailure(C.TRANSIENT, 'transient_timeout', True), now)
            now = model.due
        assert model.state == 'failed' and model.epoch == execution_limit(stage)
        assert model.claim(now + 100000) is None
        old_snapshot = vars(model).copy()
        fresh = RetryModel(stage); fresh.generation = model.generation + 1
        assert fresh.claim(0) is not None and fresh.epoch == 1
        assert vars(model) == old_snapshot


def test_poison_yields_capacity_to_healthy_job():
    poison, healthy = RetryModel('learning_preparation'), RetryModel('transcript')
    poison.fail(poison.claim(0), ContentFailure(C.TRANSIENT, 'provider_rate_limit', True), 0)
    assert poison.claim(1) is None
    assert healthy.claim(1) is not None
    healthy.state = 'completed'
    assert healthy.state == 'completed' and poison.state == 'pending'


def test_admission_limit_serialized_model_reuse_allowed_at_limit():
    active, lock = set(range(49)), Lock()
    def admit(identity):
        with lock:
            if identity in active:
                return 'reused'
            if len(active) >= 50:
                return 'busy'
            active.add(identity)
            return 'accepted'
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(admit, [100, 101]))
    assert sorted(results) == ['accepted', 'busy'] and len(active) == 50
    assert admit(0) == 'reused'


def test_async_extraction_propagates_typed_failure_without_inner_retry():
    provider = Mock(provider_name='fixture')
    provider.generate_structured.side_effect = LLMProviderError('safe', http_status=429)
    extraction = CandidateExtractionService(provider=provider, max_retries=0, propagate_failures=True)
    with pytest.raises(LLMProviderError):
        extraction.extract_segment(segment=SimpleNamespace(id=uuid4(), text='trusted source'), source_language='en')
    assert provider.generate_structured.call_count == 1


def test_time_prefetch_and_queue_defaults_are_bounded_without_new_queue():
    assert celery_app.conf.worker_concurrency == 2
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert not celery_app.conf.task_routes
    for task in (worker.process_prepared_video_v3, worker.prepare_video_learning_content):
        assert task.max_retries == 0 and not getattr(task, 'autoretry_for', ())
        assert (task.soft_time_limit, task.time_limit, task.acks_late) == (1500, 1800, False)


def test_forward_only_migration_privileges_budgets_and_admission_atomicity():
    sql = MIGRATION.read_text(encoding='utf-8')
    assert 'requires a drained running-intent cutover' in sql
    assert 'add column next_retry_at timestamptz' in sql
    assert 'or (i.next_retry_at is not null and i.next_retry_at > ts)' in sql
    assert sql.count("case when i.stage = 'transcript' then 4 else 3 end") == 3
    assert "i := v3.lock_current_content_claim(" in sql
    assert 'claim_epoch = claim_epoch + 1' in sql and 'recovery_count = recovery_count + 1' in sql
    assert 'pg_advisory_xact_lock(6202050::bigint)' in sql
    assert ">= 50 then" in sql and "errcode = 'DL002'" in sql
    assert sql.index('pg_advisory_xact_lock(') < sql.index('select * into v_video from v3.videos')
    assert sql.index('>= 50 then') < sql.index('insert into v3.video_work_intents (video_id, stage, generation)')
    assert 'anon, authenticated, service_role;' in sql
    assert 'security definer' not in sql and 'delete from' not in sql.casefold()
    assert 'session_activities' not in sql and 'assessment' not in sql
    functions = re.findall(r'create (?:or replace )?function v3\.(\w+)\(', sql)
    assert len(functions) == 5
    for function in functions:
        assert f'revoke all on function v3.{function}(' in sql
    assert sql.count("security invoker set search_path = ''") == 5
