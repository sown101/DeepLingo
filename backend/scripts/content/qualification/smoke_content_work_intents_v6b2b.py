"""Authorized development-only DB/broker/process proof; never a runtime adapter.

External source/AI fixtures are deterministic. Application orchestration,
persistence, claims, dispatch, Redis, worker and Beat use production code.
Faults are scoped to explicitly declared disposable Video UUIDs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from redis import Redis
from supabase import create_client

from app.platform.config import settings
from app.platform.supabase import supabase_service

PREFIX = "/api/v1/v3"
BASE = "http://127.0.0.1:18221"
RUN = None
ROLE = None
DIRECTORY = None
LOCK = threading.Lock()
EXECUTION = threading.Lock()
TASK_LOCAL = threading.local()
HELD = False


def guard():
    assert settings.ENVIRONMENT == "development"
    assert urlsplit(settings.SUPABASE_URL).hostname == "sqlcckgdfxyrepqawahn.supabase.co"
    assert settings.REDIS_URL and supabase_service is not None


def table(name):
    return supabase_service.schema("v3").table(name)


def rows(name, **filters):
    query = table(name).select("*")
    for key, value in filters.items():
        query = query.eq(key, str(value))
    return query.execute().data or []


def event(kind, **data):
    record = {"at": datetime.now(UTC).isoformat(), "role": ROLE, "kind": kind, **data}
    with LOCK:
        with (DIRECTORY / f"{ROLE}-events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")


def events():
    result = []
    for file in DIRECTORY.glob("*-events.jsonl"):
        for line in file.read_text(encoding="utf-8").splitlines():
            try:
                result.append(json.loads(line))
            except ValueError:
                pass
    return sorted(result, key=lambda r: r["at"])


def snapshot(video_id):
    transcripts = rows("video_transcripts", video_id=video_id)
    segments = [s for track in transcripts for s in rows("transcript_segments", transcript_id=track["id"])]
    objects = rows("learning_objects", video_id=video_id)
    video = rows("videos", id=video_id)[0]
    return {"at": datetime.now(UTC).isoformat(), "video_id": video_id,
            "processing_status": video["processing_status"], "learning_status": video["learning_status"],
            "learning_object_count": video["learning_object_count"],
            "intents": rows("video_work_intents", video_id=video_id),
            "transcripts": len(transcripts), "segments": len(segments),
            "learning_objects": len(objects), "object_ids": sorted(r["id"] for r in objects),
            "concept_ids": sorted({r["concept_id"] for r in objects})}


def wait(predicate, label, timeout=220):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ROLE == "controller":
            faults = [e for e in events() if e["kind"] == "fixture_prepare_exception"]
            if faults:
                raise RuntimeError("Fixture preparation exception: " + json.dumps(faults[-1]))
        value = predicate()
        if value:
            return value
        time.sleep(1)
    raise RuntimeError("Timed out: " + label)


def case_for(video_id):
    return next((k for k, v in RUN["videos"].items() if v["id"] == str(video_id)), None)


def install_harness():
    from app.bootstrap.wiring import content as factory, content as learning_factory
    from app.modules.content.worker import dispatch as dispatcher
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.domain.ingestion import SourceTranscriptTrack, SourceTranscriptSegment
    from app.modules.content.domain.extraction import LLMCandidateResponse
    from app.modules.content.domain.knowledge import LLMLearningObjectEnrichment
    from app.modules.content.worker import tasks as worker
    from app.modules.content.api import library as v3_library
    from celery.signals import task_prerun, task_postrun

    word = RUN["word"]
    source_text = f"The {word} denotes a durable test token."
    original_ingestion = factory.build_content_ingestion_service
    original_preparation = learning_factory.build_learning_content_preparation_service

    class Source:
        def __init__(self, delegate):
            self.delegate = delegate

        def extract_external_video_id(self, url):
            return self.delegate.extract_external_video_id(url)

        def get_original_transcript(self, external_video_id, language_code):
            if external_video_id not in {v["external_id"] for v in RUN["videos"].values()}:
                return self.delegate.get_original_transcript(external_video_id, language_code)
            return SourceTranscriptTrack(language_code="en", is_original=True,
                provider_metadata={"fixture_run": RUN["nonce"]}, segments=[
                    SourceTranscriptSegment(sequence_number=1, start_seconds=0,
                        duration_seconds=3, text=source_text)])

        def __getattr__(self, name):
            return getattr(self.delegate, name)

    class CandidateProvider:
        provider_name = "guarded_6b2b_fixture"
        model_name = "deterministic_source_grounded"

        def generate_structured(self, prompt, **kwargs):
            assert word in prompt
            return LLMCandidateResponse.model_validate({"candidates": [{
                "surface_form": word, "normalized_form": word,
                "sense_gloss": f"disposable durable token {RUN['nonce']}",
                "sense_evidence": source_text, "candidate_type": "WORD",
                "surface_occurrence_index": 1, "confidence": 1.0}]})

    class EnrichmentProvider:
        provider_name = "guarded_6b2b_fixture"
        model_name = "deterministic_source_grounded"

        def enrich(self, prompt):
            assert word in prompt
            return LLMLearningObjectEnrichment.model_validate({
                "contextual_meaning": "Mã kiểm thử bền vững trong câu nguồn.",
                "explanation": "The exact source occurrence names a disposable durable test token.",
                "difficulty": {"framework": "CEFR", "level": "A1", "score": 0.1, "confidence": 1.0},
                "learning_value": {"score": 0.5, "confidence": 1.0}, "confidence": 1.0})

    def ingestion(client):
        service = original_ingestion(client)
        service.video_provider = Source(service.video_provider)
        service.transcript_provider = Source(service.transcript_provider)
        return service

    def preparation(client):
        service = original_preparation(client)
        original = service.prepare_claimed

        def scoped(video_id):
            if case_for(video_id):
                service.resolution.extraction.extraction.provider = CandidateProvider()
                service.enrichment.provider = EnrichmentProvider()
            try:
                return original(video_id)
            except Exception as exc:
                event("fixture_prepare_exception", exception_type=type(exc).__name__,
                      code=getattr(exc, "code", None),
                      frames=[{"function": f.name, "line": f.lineno,
                               "file": Path(f.filename).name}
                              for f in traceback.extract_tb(exc.__traceback__)])
                raise
        service.prepare_claimed = scoped
        return service

    worker.build_content_ingestion_service = ingestion
    worker.build_learning_content_preparation_service = preparation
    v3_library.build_content_ingestion_service = ingestion
    original_publish = dispatcher._publish

    def publish(intent):
        case = case_for(intent.video_id)
        if ROLE == "api" and case in {"initial", "atomic"} and intent.stage == "transcript":
            event("publish_suppressed_after_commit", intent_id=str(intent.id), video_id=str(intent.video_id))
            raise ConnectionError("guarded post-commit publication failure")
        marker = DIRECTORY / "handoff-failure-injected"
        if ROLE == "worker" and case == "handoff" and intent.stage == "learning_preparation" and not marker.exists():
            marker.touch()
            event("handoff_publish_suppressed", intent_id=str(intent.id), snapshot=snapshot(str(intent.video_id)))
            raise ConnectionError("guarded post-handoff publication failure")
        task_id = original_publish(intent)
        event("published", intent_id=str(intent.id), video_id=str(intent.video_id),
              stage=intent.stage, task_id=task_id)
        return task_id

    dispatcher._publish = publish
    original_ack = VideoWorkIntentRepository.record_dispatch
    original_claim = VideoWorkIntentRepository.claim

    def ack(self, intent_id, *, accepted):
        intent = self.get(intent_id)
        if ROLE == "api" and accepted and case_for(intent.video_id) == "ack":
            event("process_exit_before_dispatch_ack", intent_id=str(intent_id))
            os._exit(86)
        return original_ack(self, intent_id, accepted=accepted)

    def claim(self, intent_id, **kwargs):
        result = original_claim(self, intent_id, **kwargs)
        event("claim", intent_id=str(intent_id), claimed=result is not None)
        return result

    VideoWorkIntentRepository.record_dispatch = ack
    VideoWorkIntentRepository.claim = claim

    @task_prerun.connect(weak=False)
    def before_task(task_id=None, task=None, args=None, **kwargs):
        global HELD
        if task.name.startswith("deeplingo."):
            event("task_started", task_id=task_id, task=task.name,
                  intent_id=args[0] if args and task.name != "deeplingo.reconcile_content_work_intents" else None)
        if task.name == "deeplingo.process_prepared_video_v3":
            # Delivery inspection has its own connection, as prefork workers
            # would. It must not race the solo-style shared service session.
            inspection_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
            intent = VideoWorkIntentRepository(inspection_client).get(UUID(args[0]))
            hold = False
            with LOCK:
                if intent is not None and case_for(intent.video_id) == "ack" and not HELD:
                    HELD = True
                    hold = True
            if hold:
                event("first_ack_delivery_held_before_claim", intent_id=args[0], task_id=task_id)
                wait(lambda: (DIRECTORY / "release-ack").exists(), "ack release", timeout=200)
        # Match the documented Windows solo worker's serialized service/client
        # use. Two delivery threads are needed only to hold one message before
        # claim while Beat's reconciler and its duplicate can still execute.
        EXECUTION.acquire()
        TASK_LOCAL.executing = True

    @task_postrun.connect(weak=False)
    def after_task(task_id=None, task=None, retval=None, **kwargs):
        if getattr(TASK_LOCAL, "executing", False):
            TASK_LOCAL.executing = False
            EXECUTION.release()
        event("task_finished", task_id=task_id, task=task.name,
              result=retval if isinstance(retval, (dict, str, int, float, type(None))) else {"type": type(retval).__name__})


def serve(mode, config):
    global RUN, ROLE, DIRECTORY
    guard()
    DIRECTORY = Path(config).parent
    RUN = json.loads(Path(config).read_text())
    ROLE = mode
    logging.getLogger("httpx").setLevel(logging.WARNING)
    install_harness()
    if mode == "api":
        import uvicorn
        from app.main import app
        uvicorn.run(app, host="127.0.0.1", port=18221, log_level="warning")
    else:
        from app.bootstrap.worker import celery_app
        if mode == "worker":
            celery_app.worker_main(["worker", "--pool=threads", "--concurrency=2",
                                   "--hostname=v6b2b-proof@%h", "--loglevel=WARNING"])
        else:
            celery_app.start(["beat", "--loglevel=INFO", "--schedule=" + str(DIRECTORY / "beat-schedule")])


def proof(output):
    global RUN, ROLE, DIRECTORY
    guard()
    ROLE = "controller"
    DIRECTORY = Path(tempfile.mkdtemp(prefix="deeplingo-v6b2b-"))
    nonce = secrets.token_hex(5)
    RUN = {"nonce": nonce, "word": "durabletoken" + nonce,
           "videos": {case: {"id": str(uuid4()), "external_id": "b" + secrets.token_hex(5)}
                      for case in ("initial", "atomic", "handoff", "ack", "rollback", "future")}}
    config = DIRECTORY / "fixture.json"
    config.write_text(json.dumps(RUN))
    processes = {}
    logs = []
    users = []
    tokens = []
    created_videos = []
    evidence = {"project_ref": "sqlcckgdfxyrepqawahn", "run": nonce,
                "external_adapters": "fixture-scoped deterministic source/AI; real production services/repos",
                "gates": {}, "snapshots": {}}
    redis = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=5, socket_timeout=5)

    def start(mode):
        stream = (DIRECTORY / (mode + ".log")).open("ab")
        logs.append(stream)
        processes[mode] = subprocess.Popen([sys.executable, "-m", "scripts.content.qualification.smoke_content_work_intents_v6b2b",
            mode, "--config", str(config)], cwd=Path(__file__).resolve().parents[3],
            stdout=stream, stderr=stream, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        evidence.setdefault("processes", []).append({"role": mode, "pid": processes[mode].pid})

    def stop(mode):
        process = processes.get(mode)
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=15)

    def api(method, path, token=None, expected=200, **kwargs):
        response = httpx.request(method, BASE + PREFIX + path,
            headers={"Authorization": "Bearer " + (token or tokens[0])}, timeout=30, **kwargs)
        assert response.status_code == expected, (path, response.status_code)
        return response.json()

    def state(case):
        return snapshot(RUN["videos"][case]["id"])

    def terminal(case):
        s = state(case)
        return s if s["learning_status"] == "ready" and all(i["state"] in {"completed", "failed"} for i in s["intents"]) else None

    def import_case(case):
        return api("POST", "/learner/me/library/videos", expected=202,
                   json={"url": "https://www.youtube.com/watch?v=" + RUN["videos"][case]["external_id"]})

    try:
        start("api")
        wait(lambda: _healthy(BASE), "API startup", timeout=30)
        with httpx.Client(timeout=30) as auth:
            for label in ("a", "b"):
                password = secrets.token_hex(24)
                email = f"deeplingo.v6b2b.{nonce}.{label}@example.invalid"
                service_headers = {"apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
                                   "Authorization": "Bearer " + settings.SUPABASE_SERVICE_ROLE_KEY}
                response = auth.post(settings.SUPABASE_URL + "/auth/v1/admin/users",
                    headers=service_headers, json={"email": email, "password": password, "email_confirm": True})
                assert response.status_code in {200, 201}
                user_id = response.json()["id"]
                users.append(user_id)
                signed = auth.post(settings.SUPABASE_URL + "/auth/v1/token?grant_type=password",
                    headers={"apikey": settings.SUPABASE_KEY}, json={"email": email, "password": password})
                assert signed.status_code == 200
                tokens.append(signed.json()["access_token"])
                api("POST", "/learner/me/initialize", token=tokens[-1],
                    json={"language_codes": ["en"], "create_profile": True})

        for case, fixture in RUN["videos"].items():
            table("videos").insert({"id": fixture["id"], "source": "youtube",
                "external_video_id": fixture["external_id"], "original_language_code": "en",
                "title": "Disposable 6B-2B " + case, "metadata": {"fixture_run": nonce}}).execute()
            created_videos.append(fixture["id"])

        # Concurrent requests use independent PostgREST connections and a barrier.
        barrier = threading.Barrier(2)
        atomic_id = RUN["videos"]["atomic"]["id"]
        def concurrent_admit(_):
            client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
            barrier.wait(timeout=10)
            return client.schema("v3").rpc("admit_video_content_work", {
                "p_user_id": users[0], "p_video_id": atomic_id, "p_action": "import"}).execute().data
        with ThreadPoolExecutor(max_workers=2) as pool:
            concurrent = list(pool.map(concurrent_admit, range(2)))
        assert len({r["intent_id"] for r in concurrent}) == 1
        assert len(rows("learner_videos", user_id=users[0], video_id=atomic_id)) == 1
        assert len(rows("video_work_intents", video_id=atomic_id)) == 1
        evidence["gates"]["concurrent_admission"] = {"requests": 2, "intent_id": concurrent[0]["intent_id"], "canonical_intents": 1}

        rollback_id = RUN["videos"]["rollback"]["id"]
        table("video_work_intents").insert({"video_id": rollback_id, "stage": "transcript",
            "generation": 2147483647, "state": "failed"}).execute()
        try:
            supabase_service.schema("v3").rpc("admit_video_content_work", {
                "p_user_id": users[0], "p_video_id": rollback_id, "p_action": "import"}).execute()
            raise AssertionError("Expected transactional overflow")
        except Exception as exc:
            assert getattr(exc, "code", None) == "22003"
        assert not rows("learner_videos", user_id=users[0], video_id=rollback_id)
        evidence["gates"]["atomic_rollback"] = {"sqlstate": "22003", "membership_after_rollback": 0}

        initial = import_case("initial")
        initial_item = initial["item"]["library_item_id"]
        s = state("initial")
        assert s["processing_status"] == "pending" and len(s["intents"]) == 1
        assert s["intents"][0]["last_dispatched_at"] is None
        assert redis.llen("celery") == 0
        evidence["snapshots"]["initial_before_recovery"] = s
        stop("api")  # Accepted PostgreSQL intent survives the application process.
        evidence["gates"]["initial_producer_exit"] = True
        start("api")
        wait(lambda: _healthy(BASE), "API restart", timeout=30)

        old = rows("video_work_intents", video_id=atomic_id)[0]
        table("videos").update({"processing_status": "failed", "processing_retryable": True,
                                 "processing_error_code": "processing_failed"}).eq("id", atomic_id).execute()
        item = rows("learner_videos", user_id=users[0], video_id=atomic_id)[0]
        retry = api("POST", f"/learner/me/library/videos/{item['id']}/retry", expected=202)
        current = rows("video_work_intents", video_id=atomic_id)
        assert sorted(i["generation"] for i in current) == [1, 2]
        assert next(i for i in current if i["id"] == old["id"])["state"] == "failed"
        evidence["gates"]["new_transcript_generation"] = {"generations": [1, 2]}

        future_id = RUN["videos"]["future"]["id"]
        table("video_work_intents").insert({"video_id": future_id, "stage": "transcript", "generation": 1,
            "next_dispatch_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat()}).execute()
        from app.modules.content.infrastructure.repositories.video_work_intents import (
            VideoWorkIntentRepository,
        )
        repository = VideoWorkIntentRepository(supabase_service)
        future_intent = rows("video_work_intents", video_id=future_id)[0]["id"]
        assert future_intent not in {str(i.id) for i in repository.due(limit=50)}
        assert len(repository.due(limit=1)) <= 1
        evidence["gates"]["due_filter_and_bound"] = True

        start("worker")
        start("beat")
        evidence["snapshots"]["initial_after_recovery"] = wait(lambda: terminal("initial"), "initial automatic recovery")
        evidence["snapshots"]["atomic_after_recovery"] = wait(lambda: terminal("atomic"), "atomic recovery")
        assert any(e["kind"] == "task_finished" and e.get("task") == "deeplingo.reconcile_content_work_intents" for e in events())
        evidence["gates"]["lost_initial_dispatch_automatic_recovery"] = True

        handoff = import_case("handoff")
        wait(lambda: any(e["kind"] == "handoff_publish_suppressed" for e in events()), "handoff fault")
        s = state("handoff")
        assert s["processing_status"] == "transcript_ready"
        prep = next(i for i in s["intents"] if i["stage"] == "learning_preparation")
        assert prep["state"] == "pending" and prep["last_dispatched_at"] is None
        evidence["snapshots"]["handoff_before_recovery"] = s
        evidence["snapshots"]["handoff_after_recovery"] = wait(lambda: terminal("handoff"), "handoff automatic recovery")
        evidence["gates"]["lost_handoff_automatic_recovery"] = True

        try:
            import_case("ack")
            raise AssertionError("Expected lost API response after publish")
        except (httpx.RemoteProtocolError, httpx.ReadError):
            pass
        assert processes["api"].wait(timeout=15) == 86
        wait(lambda: any(e["kind"] == "first_ack_delivery_held_before_claim" for e in events()), "held delivery")
        s = state("ack")
        assert s["intents"][0]["state"] == "pending" and s["intents"][0]["last_dispatched_at"] is None
        evidence["snapshots"]["ack_before_republication"] = s
        after = wait(lambda: terminal("ack"), "automatic duplicate publication")
        evidence["snapshots"]["ack_after_recovery"] = after
        ack_intent = next(i["id"] for i in after["intents"] if i["stage"] == "transcript")
        publications = [e for e in events() if e["kind"] == "published" and e["intent_id"] == ack_intent]
        assert len(publications) >= 2 and len({e["task_id"] for e in publications}) >= 2
        (DIRECTORY / "release-ack").touch()
        wait(lambda: any(e["kind"] == "claim" and e["intent_id"] == ack_intent and not e["claimed"] for e in events()), "duplicate claim rejection")
        assert len([e for e in events() if e["kind"] == "claim" and e["intent_id"] == ack_intent and e["claimed"]]) == 1
        assert after["transcripts"] == after["segments"] == after["learning_objects"] == 1
        evidence["gates"]["publish_success_ack_loss_duplicate"] = {"intent_id": ack_intent, "publications": publications, "successful_claims": 1}
        start("api")
        wait(lambda: _healthy(BASE), "API restart after committed publication", timeout=30)

        # Preparation retry uses the existing API and preserves grounded objects.
        handoff_id = RUN["videos"]["handoff"]["id"]
        before = state("handoff")
        table("videos").update({"learning_status": "failed", "learning_retryable": True}).eq("id", handoff_id).execute()
        table("video_work_intents").update({"state": "failed"}).eq("video_id", handoff_id).eq("stage", "learning_preparation").execute()
        item_id = handoff["item"]["library_item_id"]
        api("POST", f"/learner/me/library/videos/{item_id}/learning/retry", expected=202)
        after = wait(lambda: terminal("handoff"), "new preparation generation")
        assert sorted(i["generation"] for i in after["intents"] if i["stage"] == "learning_preparation") == [1, 2]
        assert before["object_ids"] == after["object_ids"]
        evidence["gates"]["preparation_retry_generation"] = {"generations": [1, 2], "objects_reused": True}

        # Public clients cannot mutate intents or invoke server-owned RPCs.
        status_codes = []
        for token in (settings.SUPABASE_KEY, tokens[0]):
            headers = {"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + token, "Content-Profile": "v3"}
            for method, path, payload in (
                ("POST", "/video_work_intents", {"video_id": atomic_id, "stage": "transcript", "generation": 99}),
                ("PATCH", "/video_work_intents?id=eq." + ack_intent, {"state": "pending"}),
                ("DELETE", "/video_work_intents?id=eq." + ack_intent, None),
                ("POST", "/rpc/admit_video_content_work", {"p_user_id": users[0], "p_video_id": atomic_id, "p_action": "import"}),
                ("POST", "/rpc/claim_video_content_work", {"p_intent_id": ack_intent}),
                ("POST", "/rpc/complete_transcript_content_work", {"p_intent_id": ack_intent}),
                ("POST", "/rpc/reset_failed_video_content_work", {"p_intent_id": ack_intent, "p_delay_seconds": 60}),
            ):
                response = httpx.request(method, settings.SUPABASE_URL + "/rest/v1" + path,
                                         headers=headers, json=payload, timeout=30)
                assert response.status_code in {401, 403}, (method, path, response.status_code)
                status_codes.append(response.status_code)
        api("GET", f"/learner/me/library/videos/{initial_item}", token=tokens[1], expected=404)
        api("POST", f"/learner/me/library/videos/{initial_item}/retry", token=tokens[1], expected=404)
        evidence["gates"]["principal_and_direct_permissions"] = {"direct_denials": status_codes, "foreign_read_retry": [404, 404]}

        for payload, expected_code in (
            ({"video_id": future_id, "stage": "bad_stage", "generation": 1}, "23514"),
            ({"video_id": future_id, "stage": "transcript", "generation": 0}, "23514"),
            ({"video_id": future_id, "stage": "transcript", "generation": 1}, "23505"),
            ({"video_id": future_id, "stage": "transcript", "generation": 2}, "23505"),
        ):
            try:
                table("video_work_intents").insert(payload).execute()
                raise AssertionError("Expected constraint rejection")
            except Exception as exc:
                assert getattr(exc, "code", None) == expected_code
        evidence["gates"]["live_constraint_rejections"] = ["23514", "23514", "23505", "23505"]
        assert future_intent not in {e.get("intent_id") for e in events() if e["kind"] == "published"}
        terminal_ids = {i["id"] for case in ("initial", "atomic", "handoff", "ack") for i in state(case)["intents"]}
        assert not terminal_ids.intersection(str(i.id) for i in repository.due(limit=50))
        evidence["gates"]["terminal_not_redispatched"] = True
        evidence["audit_before_cleanup"] = {case: state(case) for case in RUN["videos"]}
        for case in ("initial", "atomic", "handoff", "ack"):
            s = state(case)
            assert s["transcripts"] == s["segments"] == s["learning_objects"] == 1
            assert s["learning_object_count"] == 1
        evidence["events"] = events()
        evidence["verdict"] = "PASS"
    except Exception as exc:
        evidence["verdict"] = "FAIL"
        evidence["failure"] = {"type": type(exc).__name__, "message": str(exc)[:300]}
        evidence["events"] = events()
        raise
    finally:
        (DIRECTORY / "release-ack").touch()
        stop("beat")
        time.sleep(2)
        stop("api")
        stop("worker")
        concept_ids = set()
        for video_id in created_videos:
            persisted = rows("videos", id=video_id)
            assert not persisted or persisted[0]["metadata"].get("fixture_run") == nonce
            assert all(r["user_id"] in users for r in rows("learner_videos", video_id=video_id))
            concept_ids.update(r["concept_id"] for r in rows("learning_objects", video_id=video_id))
            table("learning_objects").delete().eq("video_id", video_id).execute()
            table("videos").delete().eq("id", video_id).execute()
        for concept_id in concept_ids:
            assert not rows("learning_objects", concept_id=concept_id)
            concept = rows("concepts", id=concept_id)[0]
            assert concept["normalized_text"] == RUN["word"]
            table("concepts").delete().eq("id", concept_id).execute()
        for user_id, token in zip(users, tokens):
            httpx.post(settings.SUPABASE_URL + "/auth/v1/logout?scope=global",
                headers={"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + token}, timeout=30)
        for user_id in users:
            supabase_service.auth.admin.delete_user(user_id)
        assert not any(rows("videos", id=v) or rows("video_work_intents", video_id=v) for v in created_videos)
        assert not any(rows("profiles", id=u) or rows("learner_videos", user_id=u) for u in users)
        evidence["cleanup"] = {"verified": True, "video_ids": created_videos, "user_ids": users,
                               "concept_ids": sorted(concept_ids), "only_proof_processes_stopped": True}
        evidence["events"] = events()
        Path(output).write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        for stream in logs:
            stream.close()
        print(json.dumps({"verdict": evidence.get("verdict"), "cleanup": True,
                          "evidence": output, "runtime_directory": str(DIRECTORY)}), flush=True)


def _healthy(base):
    try:
        return httpx.get(base + "/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["proof", "api", "worker", "beat"])
    parser.add_argument("--config")
    parser.add_argument("--output", default="docs/architecture/backend/durable-content-work-intents-live-v6b2b.json")
    args = parser.parse_args()
    if args.mode == "proof":
        proof(args.output)
    else:
        serve(args.mode, args.config)
