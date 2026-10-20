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
    def __init__(self, **overrides):
        self.published, self.deleted, self.calls = [], [], []
        self.rows = segments()
        self.region_row = None
        self.overrides = overrides

    def deps(self, **extra):
        values = dict(environment="development", database_host=DB, existing_video=lambda e: None,
                      learner_has_library_item=lambda learner, e: False, import_video=self.import_video,
                      run_task=self.run_task, transcript=self.transcript, save_region=self.save_region,
                      region=self.region, published=self.published)
        values.update(self.overrides, **extra)
        return phase_b.Deps(**values)

    def import_video(self, learner, url):
        self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="transcript"))
        return {"library_item_id": str(uuid.uuid4()), "video_id": str(uuid.uuid4())}

    def run_task(self, stage, intent_id):
        self.calls.append(stage)
        if stage == "transcript":
            self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="learning_preparation"))
            return {"status": "ready"}
        if stage == "learning_preparation":
            return {"status": "ready"}
        return {"status": "ready", "region_preparation_id": "r1"}

    def transcript(self, video_id):
        return {"transcript_id": "t1", "source": "ai", "segments": self.rows, "usage": {"requests": 4}}

    def save_region(self, learner, item, start_id, end_id):
        self.region_row = {"status": "ready", "usable_count": 3, "questions_status": "ready",
                           "start_segment_id": start_id, "end_segment_id": end_id,
                           "learning_object_segment_ids": [self.rows[0]["id"], end_id, end_id, end_id]}
        self.published.append(SimpleNamespace(id=uuid.uuid4(), stage="region_preparation"))

    def region(self, region_id):
        return self.region_row


def run(tmp_path, fake, **deps):
    return phase_b.run_phase_b(deps=fake.deps(**deps), ledger=bench.BudgetLedger(tmp_path / "ledger.json", 1.0),
                               learner_id=uuid.uuid4(), video_url="https://www.youtube.com/watch?v=abcdefghijk",
                               external_id="abcdefghijk", expected_database_host=DB, out=tmp_path / "out")


def test_the_full_flow_imports_prepares_and_checks_a_region_at_the_end(tmp_path):
    fake = Fake()
    result = run(tmp_path, fake)
    assert result["passed"] and fake.calls == ["transcript", "learning_preparation", "region_preparation"]
    assert list(result["stages"]) == ["import", "transcript", "transcript_check", "video_preparation",
                                      "region_admission", "region_preparation", "region_check"]
    # The region is the last ~2 minutes: 30 segments of 4 s ending at the last one.
    assert result["region_choice"] == {"start_ms": 120_000, "end_ms": 240_000, "segments": 30}
    assert result["stages"]["region_check"]["value"]["learning_objects_in_region"] == 3
    saved = json.loads((tmp_path / "out" / "result.json").read_text())
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert saved["passed"] and manifest["library_item_id"] and manifest["database_host"] == DB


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


def test_a_failed_stage_is_saved_and_later_stages_do_not_run(tmp_path):
    fake = Fake()
    fake.run_task = lambda stage, intent_id: {"status": "failed"} if stage == "transcript" else pytest.fail(stage)
    result = run(tmp_path, fake)
    assert not result["passed"] and "region_check" not in result["stages"]
    assert json.loads((tmp_path / "out" / "manifest.json").read_text())["video_id"]  # cleanup still possible


def test_a_region_that_reports_more_usable_than_it_holds_fails_the_check(tmp_path):
    fake = Fake()
    original = fake.save_region

    def save_region(*args):
        original(*args)
        fake.region_row["usable_count"] = 9

    result = run(tmp_path, fake, save_region=save_region)
    assert not result["passed"] and result["stages"]["region_check"]["status"] == "error"


def test_a_budget_stop_is_saved_and_raised(tmp_path):
    fake = Fake()

    def stop(stage, intent_id):
        raise bench.BudgetExhausted("cap")

    with pytest.raises(bench.BudgetExhausted):
        run(tmp_path, fake, run_task=stop)
    saved = json.loads((tmp_path / "out" / "result.json").read_text())
    assert saved["stages"]["transcript"]["status"] == "budget_stopped"


def test_cleanup_removes_only_the_learners_rows_of_the_manifest():
    learner = uuid.uuid4()
    manifest = {"database_host": DB, "learner_id": str(learner), "library_item_id": "item", "video_id": "video"}
    deleted = []
    removed = phase_b.cleanup(manifest, database_host=DB, learner_id=learner,
                              delete=lambda table, match: deleted.append((table, match)) or 1)
    assert deleted == [("learner_videos", {"id": "item", "user_id": str(learner)}),
                       ("learner_new_video_imports", {"video_id": "video", "user_id": str(learner)})]
    assert removed == {"learner_videos": 1, "learner_new_video_imports": 1}
    for wrong in ({"database_host": "other"}, {"learner_id": str(uuid.uuid4())}):
        with pytest.raises(SystemExit):
            phase_b.cleanup({**manifest, **wrong}, database_host=DB, learner_id=learner,
                            delete=lambda *a: pytest.fail("deleted"))


def test_dry_run_needs_no_database(tmp_path, capsys):
    args = ["run", "--video-url", "https://www.youtube.com/watch?v=abcdefghijk", "--learner-id", str(uuid.uuid4()),
            "--expected-database-host", DB, "--out", str(tmp_path / "o"), "--cap-usd", "5",
            "--transcription-model", TRANSCRIBE, "--preparation-model", PREPARE]
    for model in ("transcription", "preparation"):
        args += [f"--{model}-input-usd-per-million", "1", f"--{model}-output-usd-per-million", "1",
                 f"--{model}-max-input-tokens", "1000", f"--{model}-max-output-tokens", "1000"]
    assert phase_b.main(args) == 0
    assert "dry run" in capsys.readouterr().out
