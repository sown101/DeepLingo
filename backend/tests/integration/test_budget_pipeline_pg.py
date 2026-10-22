"""M2.3c integration: the budget pipeline through the application code, on a real local PostgreSQL.

Real: the region and video preparation services, the production provider adapter (LLM structured call, parsing into the
enrichment model), the SDK, the cost-recording factory (`build_recording_client`) and its budgeted transport, the Supabase
ledger adapter (`SupabaseAICostLedger`) with its retries and typed errors, the ledger RPCs, the work-failure RPC and the
charge read rule.

Faked, and only these: the AI host (an HTTP responder that answers chat completions) and the content stores that the
preparation services read (videos, transcripts, segments, existing objects). The ledger RPCs run as the application role
(`service_role`) through PostgreSQL, the way PostgREST runs them: one named call, one transaction, SQLSTATE in `code`.

Skipped unless DEEPLINGO_IT_PG_RUNTIME points at a disposable cluster from ledger_pg_runtime_m2_3a.sh. The psycopg2 and
dependency wheels are read from DEEPLINGO_IT_PG_SITE when set. Every test removes its own rows; a test that leaves rows
behind fails in teardown.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest

ENV_RUNTIME = "DEEPLINGO_IT_PG_RUNTIME"
ENV_SITE = "DEEPLINGO_IT_PG_SITE"
RUNTIME = os.environ.get(ENV_RUNTIME, "")
pytestmark = pytest.mark.skipif(not RUNTIME, reason=f"set {ENV_RUNTIME} to a disposable local PostgreSQL runtime")

if RUNTIME and os.environ.get(ENV_SITE):
    sys.path.insert(0, os.environ[ENV_SITE])  # psycopg2 and the locked dependencies for this interpreter

if RUNTIME:  # imported only where the suite can run; the chain runner itself is stdlib-only
    import psycopg2

    from scripts.platform import verify_content_failure_pg_m2_3c as chain
    from app.modules.content.application.enrichment import LearningObjectEnrichmentError
    from app.modules.content.application.preparation import LearningContentPreparationService
    from app.modules.content.domain.catalog import TranscriptSegment, Video, VideoTranscript
    from app.modules.content.domain.knowledge import LearningObject
    from app.modules.content.infrastructure.llm_enrichment import OpenAICompatibleLearningObjectEnrichmentProvider
    from app.modules.content.worker import tasks as worker
    from app.modules.content.worker.failure_classification import classify_content_failure
    from app.platform.config import settings
    from app.platform.llm import openai_compatible
    from app.platform.llm.cost_context import ledger_scope
    from app.platform.llm.cost_ledger import SupabaseAICostLedger
    from app.platform.llm.port import LLMProviderError
    from app.modules.content.application.region_preparation import PARTIAL_PREPARATION
    from tests.content.test_region_preparation import claim_for, occurrence, region, service

IT_DB = "deeplingo_it_pipeline"
BASE_URL = "https://ai.it.test/v1"
HOST = "ai.it.test"
MODEL = "it-flash-lite"
CAP_ONE_REQUEST = 0.003  # admits one reservation of 0.0028 USD; the second (0.00062 settled + 0.0028) is refused
CAP_PLENTY = 0.10
PRICES = json.dumps({"price_version": "it-2026-10-22", "models": {MODEL: {
    "input_usd_per_million": 0.30, "output_usd_per_million": 2.50, "max_input_tokens": 1000, "max_output_tokens": 1000}}})
USAGE = {"prompt_tokens": 400, "completion_tokens": 100, "total_tokens": 600}  # billed output 200
ACTUAL = (400 * 0.30 + 200 * 2.50) / 1_000_000  # 0.00062 USD per call
RESERVED = (1000 * 0.30 + 1000 * 2.50) / 1_000_000  # 0.0028 USD per call (the request asks for 1600, capped at 1000)
ENRICHMENT = {
    "sense_id": None, "contextual_meaning": "nghĩa trong ngữ cảnh", "explanation": "giải thích ngắn",
    "difficulty": {"framework": "cefr", "level": "A2", "score": 0.4, "confidence": 0.8, "provenance": "ai"},
    "learning_value": {"score": 0.6, "confidence": 0.7, "rationale": None}, "confidence": 0.8,
}


# --- the fake AI host -----------------------------------------------------------------------------------------------

class AiHost:
    """Answers chat completions. `plan` lists one step per request: "ok", an HTTP status, or "reset" (network error)."""

    def __init__(self):
        self.requests = 0
        self.plan: list = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        step = self.plan.pop(0) if self.plan else "ok"
        if step == "reset":
            raise httpx.ReadError("connection reset by the provider")
        if isinstance(step, int):
            return httpx.Response(step, json={"error": {"message": "temporarily unavailable"}})
        body = {"id": "c", "object": "chat.completion", "created": 0, "model": MODEL,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": json.dumps(ENRICHMENT)}}],
                "usage": USAGE}
        return httpx.Response(200, json=body)


# --- the PostgreSQL side of the ledger RPC, as PostgREST would run it ----------------------------------------------

class PgError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Faults:
    """Per-RPC fault plan, consumed one entry per call: "refuse" (never reaches the database) or "lose" (runs and commits,
    then the answer is lost). Anything else passes through."""

    def __init__(self):
        self.plan: dict[str, list[str]] = {}

    def add(self, name: str, *modes: str) -> None:
        self.plan.setdefault(name, []).extend(modes)

    def take(self, name: str) -> str | None:
        queue = self.plan.get(name)
        return queue.pop(0) if queue else None


class PgRpc:
    def __init__(self, conn, faults: Faults):
        self.conn, self.faults, self.calls = conn, faults, []

    def schema(self, name: str):
        return self

    def rpc(self, name: str, params: dict):
        return _Call(self, name, params)


class _Call:
    def __init__(self, owner: PgRpc, name: str, params: dict):
        self.owner, self.name, self.params = owner, name, params

    def execute(self):
        owner = self.owner
        owner.calls.append(self.name)
        fault = owner.faults.take(self.name)
        if fault == "refuse":
            raise OSError(f"{self.name} did not reach the database")  # no SQLSTATE: the ledger treats it as unknown
        args = ", ".join(f"{key} => %({key})s" for key in self.params)
        try:
            with owner.conn.cursor() as cur:
                cur.execute(f"select v3.{self.name}({args})", self.params)
                data = cur.fetchone()[0]
        except psycopg2.Error as exc:
            raise PgError(exc.pgcode, str(exc).strip()) from exc
        if fault == "lose":
            raise OSError(f"{self.name} committed but its answer was lost")
        return SimpleNamespace(data=data)


# --- the production enrichment boundary: real provider adapter, production error mapping --------------------------

class EnrichmentBoundary:
    """The provider adapter the enrichment service uses, with the same LLMProviderError mapping as enrichment.py. A stored
    meaning is returned before any provider call, as the production service does."""

    def __init__(self, adapter, cached=()):
        self.adapter, self.cached, self.calls = adapter, set(cached), []

    def enrich(self, object_id, *, target_language_code):
        if object_id in self.cached:
            return SimpleNamespace(contextual_meaning="đã lưu")
        self.calls.append(object_id)
        try:
            output = self.adapter.enrich(f"enrich LearningObject {object_id}")
        except LLMProviderError as exc:
            raise LearningObjectEnrichmentError(str(exc)) from exc
        return SimpleNamespace(contextual_meaning=output.contextual_meaning)


# --- fixtures -------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="session")
def pg_chain():
    log: list[dict] = []
    chain.replay(Path(RUNTIME), log, db_name=IT_DB, files=chain.replay_files(include_ledger=True))
    assert log and log[-1]["status"] == "applied", log[-1:]
    return log


def _owner(pg_chain):
    conn = psycopg2.connect(f"host={RUNTIME}/socket port={chain.PORT} dbname={IT_DB} user=postgres")
    conn.autocommit = True
    return conn


@pytest.fixture
def owner(pg_chain):
    conn = _owner(pg_chain)
    yield conn
    conn.close()


@pytest.fixture
def registry(owner):
    """Every key and video this test creates. Teardown removes them and fails the test if anything is left."""
    items = SimpleNamespace(keys=set(), videos=set())
    yield items
    keys, videos = [str(k) for k in items.keys], [str(v) for v in items.videos]
    with owner.cursor() as cur:
        cur.execute("delete from v3.ai_cost_calls where work_key = any(%s::uuid[]) or scope_id in "
                    "(select id from v3.ai_budget_scopes where scope_key = any(%s::uuid[]))", (keys, keys))
        cur.execute("delete from v3.ai_budget_scopes where scope_key = any(%s::uuid[])", (keys,))
        cur.execute("delete from v3.videos where id = any(%s::uuid[])", (videos,))
        cur.execute("select (select count(*) from v3.ai_cost_calls where work_key = any(%s::uuid[])), "
                    "(select count(*) from v3.ai_budget_scopes where scope_key = any(%s::uuid[])), "
                    "(select count(*) from v3.videos where id = any(%s::uuid[]))", (keys, keys, videos))
        residue = cur.fetchone()
    assert residue == (0, 0, 0), f"rows left after the test: calls, scopes, videos = {residue}"


@pytest.fixture
def app_db(pg_chain):
    """The application role's connection: service_role, as the worker and the ledger use it."""
    conn = _owner(pg_chain)
    with conn.cursor() as cur:
        cur.execute("set role service_role")
    yield conn
    conn.close()


@pytest.fixture
def host():
    return AiHost()


@pytest.fixture
def faults():
    return Faults()


@pytest.fixture
def ai(monkeypatch, host, app_db, faults):
    """Production wiring of the AI path: settings, the recording factory with the fake host, the ledger adapter over
    PostgreSQL, and the production provider adapter. Returns a function that sets the ledger mode and caps."""
    rpc = PgRpc(app_db, faults)
    original_factory = openai_compatible.build_recording_client

    def with_fake_host(**kwargs):
        return original_factory(**kwargs, transport=httpx.MockTransport(host))

    monkeypatch.setattr(openai_compatible, "build_recording_client", with_fake_host)
    monkeypatch.setattr(openai_compatible, "_cost_ledger", lambda: SupabaseAICostLedger(rpc))
    monkeypatch.setattr(settings, "AI_COST_PRICES", PRICES)
    monkeypatch.setattr(type(settings), "ai_uses_application_default_credentials", property(lambda _: False))

    def configure(mode: str, cap: float = CAP_PLENTY):
        monkeypatch.setattr(settings, "AI_COST_LEDGER_MODE", mode)
        monkeypatch.setattr(settings, "AI_BUDGET_REGION_CAP_USD", cap)
        monkeypatch.setattr(settings, "AI_BUDGET_VIDEO_CAP_USD", cap)
        return OpenAICompatibleLearningObjectEnrichmentProvider(api_key="it-key", base_url=BASE_URL, model_name=MODEL)

    return SimpleNamespace(configure=configure, rpc=rpc)


def _rows(owner, key) -> list[dict]:
    with owner.cursor() as cur:
        cur.execute("select state, reserved_usd, actual_usd, charged_usd, http_status, scope_id is null "
                    "from v3.ai_cost_calls where work_key = %s order by requested_at", (str(key),))
        return [{"state": row[0], "reserved": float(row[1]), "actual": None if row[2] is None else float(row[2]),
                 "charged": float(row[3]), "http_status": row[4], "unscoped": row[5]} for row in cur.fetchall()]


def _scope(owner, key) -> dict | None:
    with owner.cursor() as cur:
        cur.execute("select cap_usd, locked_at, lock_reason from v3.ai_budget_scopes where scope_key = %s", (str(key),))
        row = cur.fetchone()
    return None if row is None else {"cap": float(row[0]), "locked_at": row[1], "lock_reason": row[2]}


def _region_target(registry, start=5, end=7):
    target = region(start, end)
    registry.keys.add(target.id)
    return target


def _objects(target, count: int):
    """`count` occurrences in the region, each a different concept, so each needs its own enrichment."""
    return [occurrence(target.start_sequence + index, concept=uuid4()) for index in range(count)]


def _region_outcome(ai, target, objects, *, cached=(), mode="enforce", cap=CAP_PLENTY, propagate=True):
    built, _, _ = service(target, existing=objects, propagate=propagate)
    adapter = ai.configure(mode, cap)
    built.enrichment = EnrichmentBoundary(adapter, cached)
    return built, built.enrichment


# --- record: never refuses, one settled call per attempt -------------------------------------------------------------

def test_record_mode_settles_every_attempt_and_never_refuses(ai, host, owner, registry):
    target = _region_target(registry)
    registry.keys.add(target.id)
    objects = _objects(target, 3)
    built, boundary = _region_outcome(ai, target, objects, mode="record", cap=0.003)  # a cap that would refuse
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 3 and budget.stop is None
    assert host.requests == 3 and len(boundary.calls) == 3
    rows = _rows(owner, target.id)
    assert len(rows) == 3 and all(r["state"] == "settled" and r["unscoped"] for r in rows)
    assert all(abs(r["actual"] - ACTUAL) < 1e-9 and r["http_status"] == 200 for r in rows)
    assert _scope(owner, target.id) is None  # recording creates no budget scope, so it cannot cap anything


# --- enforce: refuse before sending, and stop the task ---------------------------------------------------------------

def test_enforce_refuses_before_sending_and_keeps_the_usable_part(ai, host, owner, registry):
    target = _region_target(registry)
    objects = _objects(target, 3)
    built, boundary = _region_outcome(ai, target, objects, cap=CAP_ONE_REQUEST)
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert host.requests == 1  # the second object was refused before any send, and the third was never tried
    assert outcome.status == "ready" and outcome.usable_count == 1
    assert outcome.failure_code == PARTIAL_PREPARATION  # usable but not complete
    assert budget.stop == "exhausted"
    assert ai.rpc.calls.count("reserve_ai_budget") == 2  # one admitted, one refused, nothing after the stop
    rows = _rows(owner, target.id)
    assert len(rows) == 1 and rows[0]["state"] == "settled" and abs(rows[0]["charged"] - ACTUAL) < 1e-9
    scope = _scope(owner, target.id)
    assert scope["cap"] == pytest.approx(CAP_ONE_REQUEST) and scope["locked_at"] is None


def test_a_refused_task_names_its_budget_failure_and_the_intent_follows(ai, host, owner, registry, app_db):
    target = _region_target(registry)
    objects = _objects(target, 2)
    built, _ = _region_outcome(ai, target, objects, cap=0.0005)  # not even the first reservation fits
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "failed" and host.requests == 0
    failure = worker._budget_stop_failure(budget)
    assert (failure.code, failure.category.value) == ("budget_exhausted", "permanent")
    video, region_id, intent = _seed_region_intent(owner, registry)
    assert _record(app_db, intent, epoch=1, failure=failure) == "failed"
    assert _intent_state(owner, intent) == ("failed", "budget_exhausted")
    assert _region_state(owner, region_id) == ("failed", "preparation_failed")


# --- ledger failures: nothing unbudgeted is sent, and a lost answer is retried on the same id -----------------------

def test_a_lost_reserve_answer_is_retried_on_the_same_id_and_sent_once(ai, host, owner, registry, faults):
    target = _region_target(registry)
    objects = _objects(target, 1)
    faults.add("reserve_ai_budget", "lose")  # committed, then the answer is lost
    built, _ = _region_outcome(ai, target, objects)
    with ledger_scope("region_preparation", target.id):
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 1
    assert host.requests == 1 and ai.rpc.calls.count("reserve_ai_budget") == 2
    rows = _rows(owner, target.id)
    assert len(rows) == 1 and rows[0]["state"] == "settled"  # one row: the retry found the committed reservation


def test_an_unreachable_ledger_sends_nothing_and_names_the_budget(ai, host, owner, registry, faults):
    target = _region_target(registry)
    objects = _objects(target, 2)
    for _ in range(3):  # every attempt of the reservation is refused before the database
        faults.add("reserve_ai_budget", "refuse")
    built, _ = _region_outcome(ai, target, objects)
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert host.requests == 0 and outcome.status == "failed"
    assert budget.stop == "unavailable"
    failure = worker._budget_stop_failure(budget)
    assert (failure.code, failure.category.value, failure.explicit_retry) == ("budget_unavailable", "transient", True)
    assert _rows(owner, target.id) == []  # nothing was reserved, so nothing is charged


def test_a_provider_outage_is_charged_in_full_and_classified_as_temporary(ai, host, owner, registry):
    target = _region_target(registry)
    objects = _objects(target, 1)
    host.plan = [503]
    built, _ = _region_outcome(ai, target, objects, propagate=True)  # production region worker propagates
    with ledger_scope("region_preparation", target.id):
        with pytest.raises(LearningObjectEnrichmentError) as info:
            built.prepare_claimed(claim_for(target))
    failure = classify_content_failure(info.value)
    assert (failure.code, failure.category.value, failure.explicit_retry) == ("provider_temporary", "transient", True)
    (row,) = _rows(owner, target.id)
    assert row["state"] == "settled" and row["http_status"] == 503 and row["actual"] is None
    assert abs(row["charged"] - RESERVED) < 1e-9  # unknown cost: the full reservation, never zero


def test_a_lost_settle_that_never_lands_is_charged_in_full_once_it_expires(ai, host, owner, registry, faults):
    target = _region_target(registry)
    objects = _objects(target, 1)
    for _ in range(3):  # the settle is refused every time: the call stays reserved
        faults.add("settle_ai_budget", "refuse")
    built, _ = _region_outcome(ai, target, objects)
    with ledger_scope("region_preparation", target.id):
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and host.requests == 1  # the learner's result is not failed by accounting
    (row,) = _rows(owner, target.id)
    assert row["state"] == "reserved" and row["charged"] == 0  # nothing moved the row
    with owner.cursor() as cur:  # simulate the reservation's lifetime passing
        cur.execute("update v3.ai_cost_calls set expires_at = now() - interval '1 second' where work_key = %s",
                    (str(target.id),))
        cur.execute("select charge_basis, charged_usd from v3.ai_cost_call_charges where work_key = %s", (str(target.id),))
        basis, charged = cur.fetchone()
    assert basis == "overdue_reserved" and abs(float(charged) - RESERVED) < 1e-9


# --- reuse: stored meanings survive a refusal and cost nothing -------------------------------------------------------

def test_a_stored_meaning_after_a_refused_object_still_counts_and_costs_nothing(ai, host, owner, registry):
    target = _region_target(registry)
    fresh, refused, stored = _objects(target, 3)
    built, boundary = _region_outcome(ai, target, [fresh, refused, stored], cached={stored.id}, cap=CAP_ONE_REQUEST)
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 2  # the fresh one and the stored one
    assert outcome.failure_code == PARTIAL_PREPARATION and budget.stop == "exhausted"
    assert host.requests == 1 and len(_rows(owner, target.id)) == 1


def test_fully_stored_meanings_make_no_ai_request_and_no_ledger_call(ai, host, owner, registry):
    target = _region_target(registry)
    objects = _objects(target, 2)
    built, _ = _region_outcome(ai, target, objects, cached={row.id for row in objects}, cap=CAP_ONE_REQUEST)
    with ledger_scope("region_preparation", target.id) as budget:
        outcome = built.prepare_claimed(claim_for(target))
    assert outcome.status == "ready" and outcome.usable_count == 2 and budget.stop is None
    assert host.requests == 0 and ai.rpc.calls == [] and _rows(owner, target.id) == []


# --- the video stage through the same path ---------------------------------------------------------------------------

def test_a_video_stopped_by_its_budget_is_partial_ready(ai, host, owner, registry):
    video_id = uuid4()
    transcript_id = uuid4()
    registry.keys.add(video_id)
    registry.videos.add(video_id)
    segments = [TranscriptSegment(id=uuid4(), transcript_id=transcript_id, sequence_number=index + 1, start_ms=0,
                                  end_ms=4000, text="ended up at segment") for index in range(2)]
    objects = [LearningObject(id=uuid4(), concept_id=uuid4(), video_id=video_id, transcript_segment_id=segment.id,
                              occurrence_index=1, evidence_text="ended up", start_codepoint=0, end_codepoint=8,
                              start_ms=0, end_ms=4000) for segment in segments]
    stores = _VideoStores(video_id, transcript_id, segments, objects)
    adapter = ai.configure("enforce", CAP_ONE_REQUEST)
    built = LearningContentPreparationService(
        videos=stores.videos, transcripts=stores.transcripts, segments=stores.segments,
        learning_objects=stores.objects, resolution=stores.resolution,
        enrichment=EnrichmentBoundary(adapter), support_language_code="vi", max_segments=20, propagate_failures=True)
    with ledger_scope("video_preparation", video_id) as budget:
        outcome = built.prepare_claimed(video_id, persist_terminal=False)
    assert outcome.status == "ready" and outcome.usable_count == 1 and budget.stop == "exhausted"
    assert host.requests == 1 and len(_rows(owner, video_id)) == 1


class _Videos:
    def __init__(self, video):
        self.video = video

    def get_by_id(self, video_id):
        return self.video if video_id == self.video.id else None


class _Transcripts:
    def __init__(self, transcript):
        self.transcript = transcript

    def list_for_video(self, video_id):
        return [self.transcript] if video_id == self.transcript.video_id else []


class _Segments:
    def __init__(self, rows):
        self.rows = rows

    def list_for_transcript(self, transcript_id):
        return [row for row in self.rows if row.transcript_id == transcript_id]

    def get_by_id(self, segment_id):
        return next((row for row in self.rows if row.id == segment_id), None)


class _Objects:
    def __init__(self, rows):
        self.rows = rows

    def list_for_video(self, video_id):
        return [row for row in self.rows if row.video_id == video_id]


class _Resolution:
    """Extraction makes no new occurrences here: the stored ones are the input under test."""

    def extract_and_resolve_by_segment_id(self, segment_id, **context):
        return SimpleNamespace(resolved=[], errors=[])


class _VideoStores:
    def __init__(self, video_id, transcript_id, segments, objects):
        video = Video(id=video_id, source="youtube", external_video_id="it-" + str(video_id)[:8],
                      original_language_code="en", title="integration", processing_status="transcript_ready",
                      learning_status="processing")
        transcript = VideoTranscript(id=transcript_id, video_id=video_id, language_code="en", is_original=True)
        self.videos = _Videos(video)
        self.transcripts = _Transcripts(transcript)
        self.segments = _Segments(segments)
        self.objects = _Objects(objects)
        self.resolution = _Resolution()


# --- the failure RPC for the region intent and its retries ----------------------------------------------------------

def _seed_region_intent(owner, registry):
    with owner.cursor() as cur:
        video, region_id, intent = chain._region_intent(cur)  # the runner's seed: running claim, region processing
    registry.videos.add(UUID(video))
    registry.keys.add(UUID(region_id))  # seeded regions are removed with their video; the key is kept for the scope check
    return video, region_id, intent


def _record(app_db, intent, *, epoch: int, failure) -> str:
    with app_db.cursor() as cur:
        cur.execute("select v3.record_content_work_failure(%s::uuid, %s::uuid, %s::bigint, %s::text, %s::text, %s::boolean)",
                    (intent, chain.TOKEN, epoch, failure.category.value, failure.code, failure.explicit_retry))
        return cur.fetchone()[0]


def _intent_state(owner, intent):
    with owner.cursor() as cur:
        cur.execute("select state, failure_code from v3.video_work_intents where id = %s", (intent,))
        return cur.fetchone()


def _region_state(owner, region_id):
    with owner.cursor() as cur:
        cur.execute("select status, failure_code from v3.video_region_preparations where id = %s", (region_id,))
        return cur.fetchone()


def test_a_transient_budget_failure_is_retried_then_exhausted_on_the_real_intent(owner, registry, app_db):
    from app.modules.content.domain.failures import ContentFailure, ContentFailureClass

    _video, region_id, intent = _seed_region_intent(owner, registry)
    transient = ContentFailure(ContentFailureClass.TRANSIENT, "budget_unavailable", True)
    assert _record(app_db, intent, epoch=1, failure=transient) == "pending"
    assert _intent_state(owner, intent) == ("pending", "budget_unavailable")
    assert _region_state(owner, region_id) == ("pending", None)
    # the third claim has no retry budget left: the same transient failure now ends the work
    with owner.cursor() as cur:
        cur.execute("update v3.video_work_intents set state = 'running', claim_token = %s, claim_epoch = 3, "
                    "claimed_at = now() - interval '1 hour', lease_expires_at = now() + interval '1 hour', "
                    "next_retry_at = null where id = %s", (chain.TOKEN, intent))
    assert _record(app_db, intent, epoch=3, failure=transient) == "failed"
    assert _intent_state(owner, intent) == ("failed", "budget_unavailable")
    assert _region_state(owner, region_id) == ("failed", "preparation_failed")


def test_a_claim_that_lost_its_lease_cannot_record_a_budget_failure(owner, registry, app_db):
    from app.modules.content.domain.failures import ContentFailure, ContentFailureClass

    _video, region_id, intent = _seed_region_intent(owner, registry)
    with owner.cursor() as cur:
        cur.execute("update v3.video_work_intents set lease_expires_at = now() - interval '1 minute', "
                    "claimed_at = now() - interval '2 hours' where id = %s", (intent,))
    with pytest.raises(psycopg2.Error) as info:
        _record(app_db, intent, epoch=1, failure=ContentFailure(ContentFailureClass.PERMANENT, "budget_exhausted"))
    assert info.value.pgcode == "DL001"
    assert _region_state(owner, region_id) == ("processing", None)  # the region was not touched by the stale claim
