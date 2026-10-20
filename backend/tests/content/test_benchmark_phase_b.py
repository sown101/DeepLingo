"""M2.2 long-video benchmark phase B harness, offline: no Gemini call, no database, no broker."""
import gzip
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "content"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return sys.modules[name]


bench = _load("benchmark_long_video")
phase_b = _load("benchmark_phase_b")

DB = "devproject.supabase.co"
TRANSCRIBE, PREPARE = "gemini-3.6-flash", "gemini-3.5-flash-lite"
PRICING = {TRANSCRIBE: bench.Pricing(1.0, 1.0, 1000, 1000), PREPARE: bench.Pricing(1.0, 1.0, 500, 500)}


def gate(tmp_path, cap=1.0):
    return phase_b.EgressGate(bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=cap), PRICING, DB)


def native(model=TRANSCRIBE):
    return httpx.Request("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                         json={"contents": []})


def chat(model=PREPARE):
    return httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                         json={"model": model, "messages": []})


def test_ai_calls_are_reserved_at_their_models_worst_case_and_settled_from_usage(tmp_path):
    g = gate(tmp_path)
    usage = {"promptTokenCount": 100, "candidatesTokenCount": 50, "totalTokenCount": 200}
    g.handle(lambda r: httpx.Response(200, json={"usageMetadata": usage}), native())
    g.handle(lambda r: httpx.Response(200, json={"usage": {"prompt_tokens": 10, "completion_tokens": 5,
                                                           "total_tokens": 40}}), chat())
    reserved = [e["reserved_usd"] for e in g.ledger.entries if "reserved_usd" in e]
    assert reserved == [pytest.approx(0.002), pytest.approx(0.001)]
    # Output is total - prompt, so reasoning tokens reported outside completion_tokens are billed.
    assert g.ledger.charged_usd == pytest.approx((100 + 100 + 10 + 30) / 1_000_000)


@pytest.mark.parametrize("usage", [None, {"prompt_tokens": 10, "completion_tokens": 5},
                                   {"prompt_tokens": 10, "completion_tokens": None, "total_tokens": 20},
                                   {"prompt_tokens": 10, "completion_tokens": 30, "total_tokens": 20}])
def test_incomplete_chat_usage_keeps_the_reservation(tmp_path, usage):
    g = gate(tmp_path)
    g.handle(lambda r: httpx.Response(200, json={"usage": usage}), chat())
    assert g.ledger.charged_usd == pytest.approx(0.001)


def test_free_hosts_pass_without_budget_and_everything_else_is_refused(tmp_path):
    g, sent = gate(tmp_path), []

    def send(request):
        sent.append(str(request.url))
        return httpx.Response(200, json={})

    g.handle(send, httpx.Request("GET", f"https://{DB}/rest/v1/videos"))
    g.handle(send, httpx.Request("GET", "https://www.googleapis.com/youtube/v3/videos?id=x"))
    for request in (httpx.Request("GET", "https://example.com/"),
                    httpx.Request("GET", "https://www.googleapis.com/drive/v3/files"),
                    httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/x:countTokens"),
                    native("gemini-9-pro"), chat("gemini-9-pro")):
        with pytest.raises(phase_b.EgressRefused):
            g.handle(send, request)
    assert len(sent) == 2 and g.ledger.entries == [] and len(g.refused) == 5


def test_a_refused_ai_call_is_never_sent_when_the_cap_is_reached(tmp_path):
    g, sent = gate(tmp_path, cap=0.0025), []
    g.handle(lambda r: sent.append(1) or httpx.Response(500), native())  # unknown cost: 0.002 charged
    with pytest.raises(bench.BudgetExhausted):
        g.handle(lambda r: sent.append(1) or httpx.Response(200, json={}), native())
    assert sent == [1]


def test_a_gzip_response_is_handed_on_decoded_once(tmp_path):
    body = gzip.compress(json.dumps({"usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                                     "ok": True}).encode())
    response = gate(tmp_path).handle(
        lambda r: httpx.Response(200, content=body, headers={"content-encoding": "gzip"}), chat())
    assert response.json()["ok"] is True


def test_install_gates_every_sync_client_and_undo_restores_it(tmp_path):
    original = httpx.HTTPTransport.handle_request
    undo = gate(tmp_path).install()
    try:
        with pytest.raises(phase_b.EgressRefused):
            httpx.Client().get("https://example.com/")  # refused before any socket is opened
        import requests
        with pytest.raises(phase_b.EgressRefused):
            requests.get("https://www.youtube.com/oembed", timeout=1)
    finally:
        undo()
    from requests.adapters import HTTPAdapter
    assert httpx.HTTPTransport.handle_request is original and HTTPAdapter.send.__name__ == "send"


# --- Orchestration ----------------------------------------------------------------------------------


def segments(count=60, length_ms=4000):
    return [{"id": str(uuid.uuid4()), "sequence_number": i + 1, "start_ms": i * length_ms,
             "end_ms": (i + 1) * length_ms} for i in range(count)]


class Fake:
    """A database that behaves like a good run unless a test changes one piece."""

    def __init__(self, rows=None, duration_ms=None):
        self.published, self.calls, self.deleted = [], [], []
        self.rows = rows or segments()
        self.duration_ms = duration_ms or self.rows[-1]["end_ms"]
        self.region_row = None
        self.open = {}  # video id or None -> open intents
        self.activity = 0
        self.written = {}  # what the database holds for this run, whatever the responses said

    def deps(self, **extra):
        values = dict(environment="development", database_host=DB, existing_video=lambda e: None,
                      learner_has_library_item=lambda learner, e: False,
                      open_intents=lambda video_id: self.open.get(video_id, []),
                      recent_intent_activity=lambda minutes: self.activity, import_video=self.import_video,
                      run_task=self.run_task, transcript=self.transcript, save_region=self.save_region,
                      region=self.region, find_run_rows=lambda learner, external: dict(self.written),
                      published=self.published)
        values.update(extra)
        return phase_b.Deps(**values)

    def import_video(self, learner, url):
        self.written = {"library_item_id": str(uuid.uuid4()), "video_id": str(uuid.uuid4())}
        self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="transcript"))
        return dict(self.written)

    def run_task(self, stage, intent_id):
        self.calls.append(stage)
        if stage == "transcript":
            self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="learning_preparation"))
            return {"status": "ready"}
        if stage == "learning_preparation":
            return {"status": "ready"}
        return {"status": "ready", "region_preparation_id": "r1"}

    def transcript(self, video_id):
        return {"transcript_id": "t1", "source": "ai", "duration_ms": self.duration_ms, "segments": self.rows,
                "usage": {"requests": 4}}

    def save_region(self, learner, item, start_id, end_id):
        self.region_row = {"status": "ready", "usable_count": 3, "questions_status": "ready",
                           "start_segment_id": start_id, "end_segment_id": end_id,
                           "learning_object_segment_ids": [self.rows[0]["id"], end_id, end_id, end_id]}
        self.written["region_preparation_ids"] = ["r1"]
        self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="region_preparation"))

    def region(self, region_id):
        return self.region_row


def run(tmp_path, fake, confirmed_isolated=True, **deps):
    return phase_b.run_phase_b(deps=fake.deps(**deps), ledger=bench.BudgetLedger(tmp_path / "ledger.json", 1.0),
                               learner_id=uuid.uuid4(), video_url="https://www.youtube.com/watch?v=abcdefghijk",
                               external_id="abcdefghijk", expected_database_host=DB, out=tmp_path / "out",
                               confirmed_isolated=confirmed_isolated)


def manifest(tmp_path):
    return json.loads((tmp_path / "out" / "manifest.json").read_text())


def test_the_full_flow_imports_prepares_and_checks_a_region_at_the_end(tmp_path):
    fake = Fake()
    result = run(tmp_path, fake)
    assert result["passed"] and result["cost_cap_holds"] and result["open_intents"] == []
    assert fake.calls == ["transcript", "learning_preparation", "region_preparation"]
    assert list(result["stages"]) == ["import", "transcript", "transcript_check", "video_preparation",
                                      "region_admission", "region_preparation", "region_check"]
    # The region is the last ~2 minutes: 30 segments of 4 s ending at the last one.
    assert result["region_choice"] == {"start_ms": 120_000, "end_ms": 240_000, "segments": 30, "duration_ms": 240_000}
    assert result["stages"]["region_check"]["value"]["learning_objects_in_region"] == 3
    saved = manifest(tmp_path)
    assert saved["library_item_id"] and saved["region_preparation_ids"] == ["r1"] and saved["database_host"] == DB


def test_the_region_respects_the_workspace_limits():
    rows = segments(100, length_ms=1000)  # 40-segment cap binds before 2 minutes
    start, end = phase_b.choose_end_region(rows)
    assert end["sequence_number"] - start["sequence_number"] + 1 == 40
    rows = segments(10, length_ms=60_000)  # long segments: as many as fit in the last 2 minutes
    start, end = phase_b.choose_end_region(rows)
    assert (start, end) == (rows[-2], rows[-1])
    rows = segments(3, length_ms=200_000)  # one segment longer than 2 minutes is still a region on its own
    start, end = phase_b.choose_end_region(rows)
    assert start == end == rows[-1]


# 1. A task that returns normally but reports failure is a failed stage (Codex, 22628e9).

@pytest.mark.parametrize("stage,value,message", [
    ("learning_preparation", {"status": "failed"}, "ended 'failed'"),
    ("learning_preparation", {"status": "retry_scheduled"}, "ended 'retry_scheduled'"),
    ("transcript", {"status": "not_claimed"}, "isolation broken"),
    ("region_preparation", {"status": "stale_claim"}, "isolation broken"),
])
def test_a_task_that_reports_failure_fails_its_stage(tmp_path, stage, value, message):
    fake = Fake()
    original = fake.run_task
    fake.run_task = lambda name, intent_id: value if name == stage else original(name, intent_id)
    result = run(tmp_path, fake, run_task=fake.run_task)
    name = {"learning_preparation": "video_preparation"}.get(stage, stage)
    assert not result["passed"] and result["stages"][name]["status"] == "rejected"
    assert message in result["stages"][name]["error"] and "region_check" not in result["stages"]


# 2. Completeness and the region's position are checked against the source duration.

def test_a_transcript_far_shorter_than_the_video_fails(tmp_path):
    fake = Fake(rows=segments(2), duration_ms=3_516_000)  # 8 s stored for a 58.6-minute video
    result = run(tmp_path, fake)
    assert not result["passed"] and result["stages"]["transcript_check"]["status"] == "rejected"
    assert "of a 3516000 ms video" in result["stages"]["transcript_check"]["error"]
    assert "region_admission" not in result["stages"]


@pytest.mark.parametrize("rows,duration,message", [
    (segments(60), 240_000 + 100_000, "covers"),  # ends 100 s before the video ends
    ([{**s, "start_ms": s["start_ms"] + 95_000, "end_ms": s["end_ms"] + 95_000} for s in segments(60)], 335_000,
     "covers"),  # starts 95 s in
    (segments(60), 100_000, "ends after the video"),
    (segments(30) + [{"id": "late", "sequence_number": 31, "start_ms": 320_000, "end_ms": 324_000}], 324_000, "gap"),
])
def test_transcript_completeness_has_bounded_tolerances(tmp_path, rows, duration, message):
    result = run(tmp_path, Fake(rows=rows, duration_ms=duration))
    assert result["stages"]["transcript_check"]["status"] == "rejected"
    assert message in result["stages"]["transcript_check"]["error"]


def test_silence_at_the_end_within_tolerance_still_passes(tmp_path):
    result = run(tmp_path, Fake(rows=segments(60), duration_ms=240_000 + 80_000))
    assert result["passed"] and result["stages"]["transcript_check"]["value"]["speech_coverage"] == 0.75


def test_a_region_that_is_not_near_the_end_fails():
    rows = segments(60)
    track = {"duration_ms": 1_000_000, "segments": rows}
    region = {"status": "ready", "usable_count": 1, "start_segment_id": rows[-30]["id"],
              "end_segment_id": rows[-1]["id"], "learning_object_segment_ids": [rows[-1]["id"]]}
    with pytest.raises(phase_b.StageRejected, match="not near the end"):
        phase_b._check_region(region, track, rows[-30], rows[-1])


def test_a_region_that_reports_more_usable_than_it_holds_fails_the_check(tmp_path):
    fake = Fake()
    original = fake.save_region

    def save_region(*args):
        original(*args)
        fake.region_row["usable_count"] = 9

    result = run(tmp_path, fake, save_region=save_region)
    assert not result["passed"] and result["stages"]["region_check"]["status"] == "rejected"


# 3. The cap only holds if no other worker can act on this database's work.

@pytest.mark.parametrize("setup,message", [
    (lambda f: None, "--confirm-isolated"),
    (lambda f: f.open.update({None: [{"id": "i", "state": "pending"}]}), "open content work"),
    (lambda f: setattr(f, "activity", 2), "changed in the last 60 minutes"),
])
def test_preflight_refuses_unless_the_database_is_isolated(tmp_path, setup, message):
    fake = Fake()
    setup(fake)
    with pytest.raises(SystemExit, match=message):
        run(tmp_path, fake, confirmed_isolated=message != "--confirm-isolated")
    assert fake.published == [] and not (tmp_path / "out" / "manifest.json").exists()


@pytest.mark.parametrize("override,message", [
    ({"environment": "production"}, "development"),
    ({"database_host": "other.supabase.co"}, "expected"),
    ({"existing_video": lambda e: {"id": "v"}}, "already in the content catalog"),
    ({"learner_has_library_item": lambda learner, e: True}, "already has"),
])
def test_preflight_refuses_before_anything_is_written(tmp_path, override, message):
    fake = Fake()
    with pytest.raises(SystemExit, match=message):
        run(tmp_path, fake, **override)
    assert fake.published == [] and not (tmp_path / "out" / "manifest.json").exists()


def test_work_left_open_means_the_cap_does_not_hold(tmp_path):
    fake = Fake()
    original = fake.run_task

    def failing_region(stage, intent_id):
        if stage == "region_preparation":
            # A transient failure: PostgreSQL schedules a retry that any real worker could pick up.
            fake.open[fake.written["video_id"]] = [{"id": intent_id, "stage": stage, "state": "pending"}]
            return {"status": "retry_scheduled"}
        return original(stage, intent_id)

    result = run(tmp_path, fake, run_task=failing_region)
    assert not result["passed"] and not result["cost_cap_holds"]
    assert result["open_intents"][0]["state"] == "pending"


def test_a_budget_stop_is_saved_and_raised(tmp_path):
    fake = Fake()

    def stop(stage, intent_id):
        raise bench.BudgetExhausted("cap")

    with pytest.raises(bench.BudgetExhausted):
        run(tmp_path, fake, run_task=stop)
    saved = json.loads((tmp_path / "out" / "result.json").read_text())
    assert saved["stages"]["transcript"]["status"] == "budget_stopped" and saved["passed"] is False


# 4. Cleanup covers every learner row and reconciles writes whose response was lost.

def test_an_import_whose_response_was_lost_is_reconciled_into_the_manifest(tmp_path):
    fake = Fake()

    def lost(learner, url):
        fake.import_video(learner, url)  # committed
        raise httpx.ReadTimeout("response lost")

    result = run(tmp_path, fake, import_video=lost)
    assert not result["passed"] and result["stages"]["import"]["status"] == "error"
    saved = manifest(tmp_path)
    assert saved["library_item_id"] == fake.written["library_item_id"]
    assert saved["reconciled"] == ["library_item_id", "video_id"]


def test_cleanup_removes_every_learner_row_and_reads_back_lost_ids():
    learner = uuid.uuid4()
    deleted = []
    found = {"library_item_id": "item", "video_id": "video", "region_preparation_ids": ["r1", "r2"]}
    removed = phase_b.cleanup(
        {"database_host": DB, "learner_id": str(learner), "external_id": "abcdefghijk",
         "library_item_id": None, "video_id": None, "region_preparation_ids": ["r1"]},
        database_host=DB, learner_id=learner, find_run_rows=lambda l, e: found,
        delete=lambda table, match: deleted.append((table, match)) or 1)
    assert deleted == [
        ("learner_region_preparation_requests", {"user_id": str(learner), "region_preparation_id": "r1"}),
        ("learner_region_preparation_requests", {"user_id": str(learner), "region_preparation_id": "r2"}),
        ("learner_videos", {"id": "item", "user_id": str(learner)}),
        ("learner_new_video_imports", {"video_id": "video", "user_id": str(learner)}),
    ]
    assert removed["reconciled"] == ["library_item_id", "video_id"]
    # Never a table of shared content.
    assert {table for table, _ in deleted} == {"learner_region_preparation_requests", "learner_videos",
                                              "learner_new_video_imports"}


def test_cleanup_refuses_another_database_or_learner():
    learner = uuid.uuid4()
    manifest_ = {"database_host": DB, "learner_id": str(learner), "external_id": "abcdefghijk"}
    for wrong in ({"database_host": "other"}, {"learner_id": str(uuid.uuid4())}):
        with pytest.raises(SystemExit):
            phase_b.cleanup({**manifest_, **wrong}, database_host=DB, learner_id=learner,
                            find_run_rows=lambda l, e: pytest.fail("read"), delete=lambda *a: pytest.fail("deleted"))


def test_dry_run_needs_no_database(tmp_path, capsys):
    args = ["run", "--video-url", "https://www.youtube.com/watch?v=abcdefghijk", "--learner-id", str(uuid.uuid4()),
            "--expected-database-host", DB, "--out", str(tmp_path / "o"), "--cap-usd", "5",
            "--transcription-model", TRANSCRIBE, "--preparation-model", PREPARE]
    for model in ("transcription", "preparation"):
        args += [f"--{model}-input-usd-per-million", "1", f"--{model}-output-usd-per-million", "1",
                 f"--{model}-max-input-tokens", "1000", f"--{model}-max-output-tokens", "1000"]
    assert phase_b.main(args) == 0
    assert "dry run" in capsys.readouterr().out


# --- Diagnostics (gaps found by the first live run, 2026-10-21) --------------------------------------


def test_classified_failures_keep_their_exception_chain():
    sink = []

    def classify(error):
        return SimpleNamespace(code="unknown_failure", category=SimpleNamespace(value="unknown"))

    try:
        try:
            raise KeyError("contextual_meaning")
        except KeyError as inner:
            raise RuntimeError("enrichment step failed") from inner
    except RuntimeError as outer:
        failure = phase_b.recording_classifier(classify, sink)(outer)
    assert failure.code == "unknown_failure" and sink[0]["failure_class"] == "unknown"
    assert [link["type"] for link in sink[0]["chain"]] == ["builtins.RuntimeError", "builtins.KeyError"]
    assert all(set(link) == {"type", "code", "where"} for link in sink[0]["chain"])
    assert "test_benchmark_phase_b.py" in sink[0]["chain"][1]["where"]


def test_backend_logs_go_to_a_file_without_request_lines(tmp_path):
    import logging

    root, before = logging.getLogger(), list(logging.getLogger().handlers)
    try:
        phase_b.log_to_file(tmp_path / "backend.log")
        logging.getLogger("app.modules.content").info("Content failure intent_id=x code=unknown_failure")
        logging.getLogger("httpx").info('HTTP Request: GET https://www.googleapis.com/youtube/v3/videos?key=SECRET')
        for handler in root.handlers:
            handler.flush()
        written = (tmp_path / "backend.log").read_text(encoding="utf-8")
        assert "Content failure" in written and "SECRET" not in written
    finally:
        for handler in root.handlers[:]:
            if handler not in before:
                root.removeHandler(handler)
                handler.close()
        logging.getLogger("httpx").setLevel(logging.NOTSET)


SECRET = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


def test_a_classified_failure_never_records_a_key_or_body():
    sink = []

    def classify(error):
        return SimpleNamespace(code="unknown_failure", category=SimpleNamespace(value="unknown"))

    try:
        try:
            raise httpx.HTTPStatusError(f"GET https://www.googleapis.com/youtube/v3/videos?key={SECRET}",
                                        request=httpx.Request("GET", "https://x"), response=httpx.Response(400))
        except httpx.HTTPStatusError as inner:
            raise RuntimeError(f"provider body {{'candidates': [], 'key': '{SECRET}'}}") from inner
    except RuntimeError as outer:
        phase_b.recording_classifier(classify, sink)(outer)
    assert SECRET not in json.dumps(sink) and len(sink[0]["chain"]) == 2


def test_a_refused_requests_call_keeps_no_query_string(tmp_path):
    g = gate(tmp_path)
    undo = g.install()
    try:
        import requests
        with pytest.raises(phase_b.EgressRefused):
            requests.get(f"https://www.youtube.com/oembed?url=x&key={SECRET}", timeout=1)
    finally:
        undo()
    assert g.refused == ["requests www.youtube.com/oembed"]


def test_a_stage_error_holds_no_message(tmp_path):
    fake = Fake()

    def leaky(learner, url):
        raise RuntimeError(f"import failed for https://www.googleapis.com/youtube/v3/videos?key={SECRET}")

    result = run(tmp_path, fake, import_video=leaky)
    assert result["stages"]["import"]["error"]["type"] == "builtins.RuntimeError"
    assert SECRET not in (tmp_path / "out" / "result.json").read_text(encoding="utf-8")


# --- Retry mode: preparation only, on the existing phase B video ------------------------------------

VIDEO = "15416843-c22f-4951-a193-f12506e26522"


class RetryFake(Fake):
    """The phase B video: transcript ready, preparation failed and retryable, A26 applied."""

    def __init__(self, **state):
        super().__init__()
        self.state = {"processing_status": "transcript_ready", "learning_status": "failed",
                      "learning_retryable": True, **state}
        self.retried = []

    def deps(self, **extra):
        values = dict(existing_video=lambda e: {"id": VIDEO}, video_state=lambda video_id: dict(self.state),
                      a26_available=lambda: True, retry_learning=self.retry_learning, import_video=self.readd)
        values.update(extra)
        return super().deps(**values)

    def readd(self, learner, url):  # an existing transcript-ready video: association only, no work
        self.written = {"library_item_id": str(uuid.uuid4()), "video_id": VIDEO}
        return dict(self.written)

    def retry_learning(self, learner, item):
        self.retried.append(item)
        self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="learning_preparation"))
        return {"command_status": "learning_retry_accepted", "library_item_id": item}

    def run_task(self, stage, intent_id):
        assert stage != "transcript", "a preparation-only retry never transcribes"
        self.calls.append(stage)
        if stage == "learning_preparation":
            return {"status": "ready"}
        return {"status": "ready", "region_preparation_id": "r1"}


def retry(tmp_path, fake, confirmed_isolated=True, **deps):
    return phase_b.run_retry(deps=fake.deps(**deps), ledger=bench.BudgetLedger(tmp_path / "ledger.json", 1.0),
                             learner_id=uuid.uuid4(), video_url="https://www.youtube.com/watch?v=B-yFC4n6nfA",
                             external_id="B-yFC4n6nfA", expected_database_host=DB, out=tmp_path / "out",
                             confirmed_isolated=confirmed_isolated)


def test_retry_prepares_the_existing_video_and_its_end_region_without_transcribing(tmp_path):
    fake = RetryFake()
    result = retry(tmp_path, fake)
    assert result["passed"] and result["cost_cap_holds"]
    assert list(result["stages"]) == ["readd", "retry_admission", "video_preparation", "transcript_check",
                                      "region_admission", "region_preparation", "region_check"]
    assert fake.calls == ["learning_preparation", "region_preparation"] and len(fake.retried) == 1
    saved = manifest(tmp_path)
    assert saved["mode"] == "retry_preparation" and saved["video_id"] == VIDEO and saved["library_item_id"]


@pytest.mark.parametrize("change,message", [
    ({"existing_video": lambda e: None}, "already in the content catalog"),
    ({"video_state": lambda v: {"processing_status": "processing", "learning_status": "failed",
                                "learning_retryable": True}}, "transcript is not ready"),
    ({"video_state": lambda v: {"processing_status": "transcript_ready", "learning_status": "ready",
                                "learning_retryable": False}}, "not retryable"),
    ({"video_state": lambda v: {"processing_status": "transcript_ready", "learning_status": "failed",
                                "learning_retryable": False}}, "not retryable"),
    ({"a26_available": lambda: False}, "A26"),
    ({"learner_has_library_item": lambda learner, e: True}, "already has"),
    ({"environment": "production"}, "development"),
    ({"retry_learning": None}, "retry mode needs"),
])
def test_retry_preflight_refuses_before_anything_is_written(tmp_path, change, message):
    fake = RetryFake()
    with pytest.raises(SystemExit, match=message):
        retry(tmp_path, fake, **change)
    assert fake.published == [] and fake.retried == [] and not (tmp_path / "out" / "manifest.json").exists()


@pytest.mark.parametrize("setup,message", [
    (lambda f: None, "--confirm-isolated"),
    (lambda f: f.open.update({None: [{"id": "i", "state": "pending"}]}), "open content work"),
    (lambda f: setattr(f, "activity", 1), "changed in the last 60 minutes"),
])
def test_retry_preflight_keeps_the_isolation_conditions(tmp_path, setup, message):
    fake = RetryFake()
    setup(fake)
    with pytest.raises(SystemExit, match=message):
        retry(tmp_path, fake, confirmed_isolated=message != "--confirm-isolated")
    assert fake.retried == []


def test_readding_that_admits_work_stops_before_the_retry(tmp_path):
    fake = RetryFake()

    def readd_with_work(learner, url):
        fake.published.append(SimpleNamespace(id=uuid.uuid4(), stage="learning_preparation"))
        return fake.readd(learner, url)

    result = retry(tmp_path, fake, import_video=readd_with_work)
    assert result["stages"]["readd"]["status"] == "rejected" and "expected none" in result["stages"]["readd"]["error"]
    assert fake.retried == [] and fake.calls == [] and not result["passed"]
    assert manifest(tmp_path)["library_item_id"]  # reconciled for cleanup


def test_a_retry_the_backend_does_not_accept_runs_nothing(tmp_path):
    fake = RetryFake()
    result = retry(tmp_path, fake, retry_learning=lambda learner, item: {"command_status": "reused"})
    assert result["stages"]["retry_admission"]["status"] == "rejected" and fake.calls == []


def test_a_failed_retry_stops_before_the_region_and_leaves_no_open_work(tmp_path):
    fake = RetryFake()
    original = fake.run_task
    fake.run_task = lambda stage, intent_id: {"status": "failed"} if stage == "learning_preparation" else original(stage, intent_id)
    result = retry(tmp_path, fake, run_task=fake.run_task)
    assert result["stages"]["video_preparation"]["status"] == "rejected"
    assert "region_admission" not in result["stages"] and result["cost_cap_holds"] and not result["passed"]


def test_transcript_work_during_a_retry_is_rejected(tmp_path):
    fake = RetryFake()
    original = fake.retry_learning

    def retry_and_transcribe(learner, item):
        fake.published.append(SimpleNamespace(id=uuid.uuid4(), stage="transcript"))
        return original(learner, item)

    result = retry(tmp_path, fake, retry_learning=retry_and_transcribe)
    assert not result["passed"] and "transcript_check" not in result["stages"]


def test_retry_dry_run_prices_only_the_preparation_model(tmp_path, capsys):
    args = ["retry", "--video-url", "https://www.youtube.com/watch?v=B-yFC4n6nfA", "--learner-id", str(uuid.uuid4()),
            "--expected-database-host", DB, "--out", str(tmp_path / "o"), "--cap-usd", "2",
            "--preparation-model", PREPARE, "--preparation-input-usd-per-million", "0.30",
            "--preparation-output-usd-per-million", "2.50", "--preparation-max-input-tokens", "32000",
            "--preparation-max-output-tokens", "65536", "--confirm-isolated"]
    assert phase_b.main(args) == 0
    out = capsys.readouterr().out
    assert "retry preparation of B-yFC4n6nfA" in out and "dry run" in out and TRANSCRIBE not in out
