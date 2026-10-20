"""M2.2 long-video benchmark harness, fully offline: no Gemini call, no database."""
import importlib.util
import json
import sys
import threading
from pathlib import Path

import httpx
import pytest

from app.modules.content.application.ports import ContentProviderFailure
from app.modules.content.infrastructure.gemini_transcription import GeminiYouTubeTranscriber

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "content" / "benchmark_long_video.py"
_spec = importlib.util.spec_from_file_location("benchmark_long_video", SCRIPT)
bench = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("benchmark_long_video", bench)  # dataclasses resolve their module by name
_spec.loader.exec_module(bench)

# 1 USD per million tokens both ways; a request reserves (1000 + 1000) tokens = 0.002 USD.
PRICING = bench.Pricing(input_usd_per_million=1.0, output_usd_per_million=1.0,
                        max_input_tokens=1000, max_output_tokens=1000)
RESERVE = PRICING.worst_case_usd
USAGE = {"promptTokenCount": 300, "candidatesTokenCount": 100, "thoughtsTokenCount": 100,
         "totalTokenCount": 500}  # 0.0005 USD
ACTUAL = 0.0005


def ok_body(usage=USAGE):
    body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(
        {"language": "en", "segments": [{"start": "00:01.0", "end": "00:04.0", "text": "hello world"}]})}]}}],
        "modelVersion": "fake-model"}
    if usage is not None:
        body["usageMetadata"] = usage
    return body


def transcriber(ledger, handler, *, max_parallel=4, max_attempts=2):
    transport = bench.BudgetedTransport(httpx.MockTransport(handler), ledger, PRICING)
    return GeminiYouTubeTranscriber(api_key="offline", model="fake-model", catalog_languages=lambda: ["en"],
                                    max_parallel=max_parallel, max_attempts=max_attempts, transport=transport)


def test_no_request_is_sent_once_the_cap_is_reached(tmp_path):
    sent = []
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=RESERVE * 3)
    t = transcriber(ledger, lambda request: sent.append(1) or httpx.Response(200, json=ok_body()), max_parallel=1)
    with pytest.raises(bench.BudgetExhausted):
        t.transcribe("abcdefghijk", 600)  # 10 clips; the cap admits fewer
    assert ledger.wait_idle(5)
    # Each request is admitted against the worst case, so the charged total never passes the cap.
    assert ledger.charged_usd <= ledger.cap_usd
    assert len(sent) == len([e for e in ledger.entries if "reserved_usd" in e])
    assert len(sent) >= 3  # actual costs are below the reservation, so more requests fit than 3 worst cases


def test_retries_are_reserved_and_an_unknown_cost_is_charged_in_full(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json=ok_body())

    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    result = transcriber(ledger, handler, max_parallel=1).transcribe("abcdefghijk", 60)
    assert [s.text for s in result.segments] == ["hello world"] and len(calls) == 2
    charged = [e for e in ledger.entries if "charged_usd" in e]
    assert [(e["outcome"], e["cost_known"]) for e in charged] == [("http_500", False), ("http_200", True)]
    assert ledger.charged_usd == pytest.approx(RESERVE + ACTUAL)


def test_a_success_without_usage_is_not_free(tmp_path):
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    transcriber(ledger, lambda request: httpx.Response(200, json=ok_body(usage=None))).transcribe("abcdefghijk", 60)
    assert ledger.charged_usd == pytest.approx(RESERVE)


def test_a_network_error_is_charged_in_full(tmp_path):
    def handler(request):
        raise httpx.ConnectError("offline")

    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    with pytest.raises(ContentProviderFailure):
        transcriber(ledger, handler, max_parallel=1).transcribe("abcdefghijk", 60)
    assert ledger.charged_usd == pytest.approx(2 * RESERVE)  # both attempts


def test_requests_in_flight_count_against_the_cap(tmp_path):
    release, arrived, sent = threading.Event(), threading.Semaphore(0), []

    def handler(request):
        sent.append(1)
        arrived.release()
        release.wait(5)
        return httpx.Response(200, json=ok_body())

    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=RESERVE * 2)
    t = transcriber(ledger, handler, max_parallel=4, max_attempts=1)
    outcome = {}
    worker = threading.Thread(target=lambda: outcome.setdefault("error", _raises(t, "abcdefghijk", 240)))
    worker.start()
    assert arrived.acquire(timeout=5) and arrived.acquire(timeout=5)
    # Two reservations fill the cap while both are still in flight: the other clips are never sent.
    assert not arrived.acquire(timeout=0.3)
    release.set()
    worker.join(10)
    assert isinstance(outcome["error"], bench.BudgetExhausted)
    assert ledger.wait_idle(5) and len(sent) == 2
    assert ledger.charged_usd == pytest.approx(2 * ACTUAL)


def _raises(t, video_id, duration):
    try:
        t.transcribe(video_id, duration)
    except Exception as exc:  # noqa: BLE001 - the test inspects it
        return exc
    return None


def test_a_cost_above_its_reservation_halts_the_ledger(tmp_path):
    big = {"promptTokenCount": 5000, "candidatesTokenCount": 0, "totalTokenCount": 5000}
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    t = transcriber(ledger, lambda request: httpx.Response(200, json=ok_body(usage=big)), max_parallel=1)
    t.transcribe("abcdefghijk", 60)
    assert ledger.halted and ledger.charged_usd == pytest.approx(0.005)
    with pytest.raises(bench.BudgetHalted):
        t.transcribe("abcdefghijk", 60)
    videos = [{"key": k, "video_id": "abcdefghijk", "language": "en", "duration_seconds": 60} for k in "ab"]
    seen = []
    results = bench.run(videos, tmp_path, tmp_path / "out", ledger, lambda video: seen.append(video["key"]) or _segments())
    assert seen == ["a"] and len(results) == 1  # a halted ledger ends the run after the current video


def test_a_restart_keeps_what_was_spent_and_charges_requests_left_in_flight(tmp_path):
    path = tmp_path / "ledger.json"
    first = bench.BudgetLedger(path, cap_usd=1.0)
    first.settle(first.reserve(RESERVE, "a"), ACTUAL, "http_200")
    first.reserve(RESERVE, "b")  # the process dies before this response arrives
    resumed = bench.BudgetLedger(path, cap_usd=1.0)
    assert resumed.charged_usd == pytest.approx(ACTUAL + RESERVE) and not resumed.reservations
    assert resumed.entries[-1]["outcome"] == "unknown_after_restart"
    assert bench.BudgetLedger(path, cap_usd=1.0).charged_usd == pytest.approx(ACTUAL + RESERVE)  # charged once
    with pytest.raises(ValueError):
        bench.BudgetLedger(path, cap_usd=2.0)


def _segments(n=1):
    return type("T", (), {"segments": [type("S", (), {"start": 1.0, "end": 4.0, "text": "hello world"})()] * n,
                          "language": "en", "usage": {"requests": 1}})()


def test_run_saves_each_result_continues_after_a_failure_and_stops_on_budget(tmp_path):
    out, refs = tmp_path / "out", tmp_path / "refs"
    refs.mkdir()
    (refs / "a.json").write_text(json.dumps({"segments": [{"start": 1.0, "end": 4.0, "text": "Hello, world!"}]}))
    ledger = bench.BudgetLedger(out / "ledger.json", cap_usd=1.0)
    videos = [{"key": k, "video_id": "abcdefghijk", "language": "en", "duration_seconds": 60} for k in "abcd"]

    def transcribe(video):
        if video["key"] == "b":
            raise ContentProviderFailure("provider_temporary", transient=True)
        if video["key"] == "c":
            raise bench.BudgetExhausted("cap")
        return _segments()

    results = bench.run(videos, refs, out, ledger, transcribe, expected_failures=(ContentProviderFailure,))
    assert [r["status"] for r in results] == ["ok", "failed", "budget_stopped"]
    assert results[0]["scores"]["f1"] == 1.0 and results[0]["scores"]["wer"] == 0.0
    assert results[1]["code"] == "provider_temporary"
    assert not (out / "d.json").exists()
    summary = json.loads((out / "summary.json").read_text())
    assert [v["status"] for v in summary["videos"]] == ["ok", "failed", "budget_stopped"]

    # Resuming redoes only the stopped video and what follows, against the same ledger total.
    seen = []
    resumed = bench.BudgetLedger(out / "ledger.json", cap_usd=1.0)
    results = bench.run(videos, refs, out, resumed, lambda video: seen.append(video["key"]) or _segments(),
                        expected_failures=(ContentProviderFailure,))
    assert seen == ["c", "d"] and [r["status"] for r in results] == ["ok", "failed", "ok", "ok"]


def test_run_stops_after_a_video_whose_requests_never_settle(tmp_path):
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    videos = [{"key": k, "video_id": "abcdefghijk", "language": "en", "duration_seconds": 60} for k in "ab"]

    def transcribe(video):
        ledger.reserve(RESERVE, "stuck")
        return _segments()

    results = bench.run(videos, tmp_path, tmp_path / "out", ledger, transcribe, settle_timeout_seconds=0.05)
    assert len(results) == 1 and results[0]["settled"] is False


def test_scores():
    ref = [{"start": 0.0, "end": 4.0, "text": "The elephants can live"}]
    assert bench.score([{"start": 0.0, "end": 4.0, "text": "the elephants can live"}], ref, "en")["f1"] == 1.0
    shifted = bench.score([{"start": 10.0, "end": 14.0, "text": "the elephants can live"}], ref, "en")
    assert shifted["f1"] == 0.0 and shifted["text_recall"] == 1.0 and shifted["wer"] == 0.0
    wrong = bench.score([{"start": 0.0, "end": 4.0, "text": "the elephant can live"}], ref, "en")
    assert wrong["wer"] == pytest.approx(0.25)
    zh = bench.score([{"start": 0.0, "end": 2.0, "text": "你好，世界"}], [{"start": 0.0, "end": 2.0, "text": "你好世界"}], "zh")
    assert zh["f1"] == 1.0


def test_dry_run_sends_nothing_and_results_stay_outside_the_repository(tmp_path, capsys):
    videos = tmp_path / "videos.json"
    videos.write_text(json.dumps([{"key": "en-60", "video_id": "abcdefghijk", "language": "en",
                                   "duration_seconds": 3600}]))
    prices = ["--model", "gemini-3.6-flash", "--cap-usd", "8", "--input-usd-per-million", "1", "--output-usd-per-million", "1",
              "--max-input-tokens", "1000", "--max-output-tokens", "1000"]
    assert bench.main(["--videos", str(videos), "--references", str(tmp_path), "--out", str(tmp_path / "o"), *prices]) == 0
    assert "worst case 0.24 USD" in capsys.readouterr().out  # 60 clips x 2 attempts x 0.002
    with pytest.raises(SystemExit):
        bench.main(["--videos", str(videos), "--references", str(tmp_path), "--out", str(SCRIPT.parent), *prices])


# --- Codex review of ae9b25b ------------------------------------------------------------------------


@pytest.mark.parametrize("usage", [
    {"promptTokenCount": 300, "totalTokenCount": 500},  # no candidates count
    {"promptTokenCount": 300, "candidatesTokenCount": None, "totalTokenCount": 500},
    {"promptTokenCount": 300, "candidatesTokenCount": 100},  # no total
    {"promptTokenCount": 300, "candidatesTokenCount": 100, "thoughtsTokenCount": None, "totalTokenCount": 500},
    {"promptTokenCount": 300, "candidatesTokenCount": 300, "totalTokenCount": 500},  # inconsistent with the total
    {"promptTokenCount": "300", "candidatesTokenCount": 100, "totalTokenCount": 500},
    {"promptTokenCount": 300, "candidatesTokenCount": True, "totalTokenCount": 500},
])
def test_incomplete_usage_keeps_the_whole_reservation(tmp_path, usage):
    assert PRICING.cost(usage) is None
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    transcriber(ledger, lambda request: httpx.Response(200, json=ok_body(usage=usage))).transcribe("abcdefghijk", 60)
    assert ledger.charged_usd == pytest.approx(RESERVE)


def test_thinking_is_billed_from_the_total_even_when_its_count_is_omitted():
    assert PRICING.cost({"promptTokenCount": 300, "candidatesTokenCount": 100, "totalTokenCount": 900}) \
        == pytest.approx((300 + 600) / 1_000_000)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, 0.0])
def test_non_finite_or_non_positive_amounts_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=bad)
    with pytest.raises(ValueError):
        bench.Pricing(bad, 1.0, 1000, 1000)
    with pytest.raises(ValueError):
        bench.Pricing(1.0, bad, 1000, 1000)
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    with pytest.raises(bench.BudgetHalted):
        ledger.reserve(bad, "x")
    assert not ledger.reservations


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -0.5])
def test_a_non_finite_actual_cost_charges_the_reservation(tmp_path, bad):
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    ledger.settle(ledger.reserve(RESERVE, "x"), bad, "http_200")
    assert ledger.charged_usd == pytest.approx(RESERVE) and not ledger.halted


def test_a_nan_cap_in_a_ledger_file_cannot_be_resumed(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps({"cap_usd": "NaN", "charged_usd": 0, "reservations": {}, "entries": []}))
    with pytest.raises(ValueError):
        bench.BudgetLedger(path, cap_usd=float("nan"))
    path.write_text(json.dumps({"cap_usd": 1.0, "charged_usd": "NaN", "reservations": {}, "entries": []}))
    with pytest.raises(ValueError):
        bench.BudgetLedger(path, cap_usd=1.0)


def test_curly_and_straight_apostrophes_score_the_same():
    ref = [{"start": 0.0, "end": 2.0, "text": "Weren’t they here?"}]
    result = bench.score([{"start": 0.0, "end": 2.0, "text": "weren't they here"}], ref, "en")
    assert result["f1"] == 1.0 and result["wer"] == 0.0


def test_the_model_is_explicit(tmp_path):
    videos = tmp_path / "videos.json"
    videos.write_text("[]")
    with pytest.raises(SystemExit):
        bench.main(["--videos", str(videos), "--references", str(tmp_path), "--out", str(tmp_path / "o"),
                    "--cap-usd", "8", "--input-usd-per-million", "1", "--output-usd-per-million", "1",
                    "--max-input-tokens", "1000", "--max-output-tokens", "1000"])


def test_wer_counts_one_substitution_once():
    assert bench.word_error_rate(["b", "a"], ["a", "a"]) == 0.5
    assert bench.word_error_rate(["a", "x", "b", "c"], ["a", "b", "c"]) == pytest.approx(1 / 3)  # one insertion
    assert bench.word_error_rate(["a", "c"], ["a", "b", "c"]) == pytest.approx(1 / 3)  # one deletion
    assert bench.word_error_rate([], ["a", "b"]) == 1.0
    assert bench.word_error_rate(["a"], []) == 0.0


def test_local_f1_finds_the_maximum_matching_not_the_nearest_first():
    # Nearest-first pairs 3.0 with 5.0 and leaves 7.0 unmatched; the maximum is 3.0-0.0 and 7.0-5.0.
    result = bench.local_f1([("x", 3.0), ("x", 7.0)], [("x", 0.0), ("x", 5.0)])
    assert result["precision"] == 1.0 and result["recall"] == 1.0
    assert bench.local_f1([("x", 7.0), ("x", 3.0)], [("x", 5.0), ("x", 0.0)])["f1"] == 1.0  # order-independent
    assert bench.local_f1([("x", 3.1)], [("x", 0.0)])["f1"] == 0.0  # outside the 3 s window
    assert bench.local_f1([("x", 1.0), ("x", 1.5)], [("x", 1.2)])["precision"] == 0.5  # one-to-one


def test_a_compressed_response_reaches_the_adapter_decoded_once(tmp_path):
    # Google answers with Content-Encoding: gzip; the transport reads (decodes) the body to price it.
    import gzip

    def handler(request):
        body = gzip.compress(json.dumps(ok_body()).encode())
        return httpx.Response(200, content=body, headers={"content-encoding": "gzip", "content-type": "application/json",
                                                          "content-length": str(len(body))})

    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    result = transcriber(ledger, handler).transcribe("abcdefghijk", 60)
    assert [s.text for s in result.segments] == ["hello world"]
    assert ledger.charged_usd == pytest.approx(ACTUAL)


def test_an_unexpected_error_stops_the_run_and_is_redone_next_time(tmp_path):
    # The first live run hit a harness bug (httpx.DecodingError) and went on to the next video, spending again.
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    videos = [{"key": k, "video_id": "abcdefghijk", "language": "en", "duration_seconds": 60} for k in "ab"]
    seen = []

    def broken(video):
        seen.append(video["key"])
        raise httpx.DecodingError("incorrect header check")

    results = bench.run(videos, tmp_path, tmp_path / "out", ledger, broken, expected_failures=(ContentProviderFailure,))
    assert seen == ["a"] and results[0]["status"] == "error"
    assert results[0]["error"]["type"] == "httpx.DecodingError" and "incorrect header" not in json.dumps(results[0])
    results = bench.run(videos, tmp_path, tmp_path / "out", ledger, lambda video: seen.append(video["key"]) or _segments(),
                        expected_failures=(ContentProviderFailure,))
    assert seen == ["a", "a", "b"] and [r["status"] for r in results] == ["ok", "ok"]


def test_a_quote_mark_is_not_a_word():
    # Scorer v1 counted the lone "'" of "'tours'" as a word in the first live run.
    assert bench.tokens("They called them 'tours' for years' worth", "en") == ["they", "called", "them", "tours", "for",
                                                                             "years", "worth"]
    assert bench.tokens("don't ' rock'n'roll", "en") == ["don't", "rock'n'roll"]


def test_rescore_keeps_the_earlier_scores_and_sends_nothing(tmp_path, capsys):
    out, refs = tmp_path / "out", tmp_path / "refs"
    out.mkdir(), refs.mkdir()
    (refs / "a.json").write_text(json.dumps({"segments": [{"start": 0.0, "end": 2.0, "text": "the 'tours' began"}]}))
    old = {"precision": 0.75, "recall": 0.75, "f1": 0.75, "wer": 0.25, "text_recall": 0.75}
    (out / "a.json").write_text(json.dumps({"key": "a", "status": "ok", "language": "en", "scores": old,
                                            "segments": [{"start": 0.0, "end": 2.0, "text": "the tours began"}]}))
    (out / "b.json").write_text(json.dumps({"key": "b", "status": "failed", "language": "en"}))
    (out / "ledger.json").write_text(json.dumps({"cap_usd": 1.0, "charged_usd": 0.5, "reservations": {}, "entries": []}))
    assert bench.main(["rescore", "--references", str(refs), "--out", str(out)]) == 0
    record = json.loads((out / "a.json").read_text())
    assert record["scorer_version"] == bench.SCORER_VERSION and record["scores"]["wer"] == 0.0
    assert record["scores_history"] == [{"scorer_version": 1, "reference_version": 1, "scores": old}]
    assert "a scorer 1->2 reference 1->1" in capsys.readouterr().out
    # Running it again changes nothing; the failed result and the ledger are untouched.
    assert bench.rescore(out, refs) == []
    assert json.loads((out / "b.json").read_text()) == {"key": "b", "status": "failed", "language": "en"}
    assert json.loads((out / "ledger.json").read_text())["charged_usd"] == 0.5


# --- Reference correction (Codex: fix verified labels, keep the original, rescore offline) ----------

LABELS = ["[Narrator]", "(calm instrumental music)", "(audience laughs)", "[\u266a OUTRO]"]


def test_only_verified_labels_are_removed_and_other_brackets_stay():
    reference = {"source": "cache", "segments": [
        {"start": 0.0, "end": 4.0, "text": "- [Narrator] This footage shows the campus."},
        {"start": 4.0, "end": 8.0, "text": "(calm instrumental music) - [Narrator] Apple hired a studio."},
        {"start": 8.0, "end": 12.0, "text": "One Lucite Ball (One Moon Rock) and a plaque"},
        {"start": 12.0, "end": 14.0, "text": "[\u266a OUTRO]"},
    ]}
    hypothesis = [{"start": 0.0, "end": 8.0, "text": "This footage shows the campus. Apple hired a studio."},
                  {"start": 8.0, "end": 12.0, "text": "One Lucite ball, one moon rock, and a plaque"}]
    corrected, changes = bench.correct_reference(reference, LABELS, hypothesis)
    assert [s["text"] for s in corrected["segments"]] == [
        "- This footage shows the campus.", "- Apple hired a studio.",
        "One Lucite Ball (One Moon Rock) and a plaque", ""]
    assert corrected["reference_version"] == 2 and corrected["corrected_from"] == "cache"
    assert [c["segment"] for c in changes] == [0, 1, 3]
    assert changes[1]["removed"] == ["[Narrator]", "(calm instrumental music)"]
    assert all(c["label_words_heard_nearby"] == [] for c in changes)
    assert reference["segments"][0]["text"] == "- [Narrator] This footage shows the campus."  # original untouched


def test_a_label_word_the_model_heard_is_flagged():
    reference = {"segments": [{"start": 0.0, "end": 3.0, "text": "[Narrator] Hello there"}]}
    _, changes = bench.correct_reference(reference, ["[Narrator]"],
                                         [{"start": 0.0, "end": 3.0, "text": "The narrator says hello there"}])
    assert changes[0]["label_words_heard_nearby"] == ["narrator"]


def test_a_corrected_reference_is_rescored_and_both_versions_are_kept(tmp_path):
    out, refs, fixed = tmp_path / "out", tmp_path / "refs", tmp_path / "fixed"
    out.mkdir(), refs.mkdir(), fixed.mkdir()
    original = {"segments": [{"start": 0.0, "end": 4.0, "text": "[Narrator] the tours began"}]}
    (refs / "a.json").write_text(json.dumps(original))
    (out / "a.json").write_text(json.dumps({"key": "a", "status": "ok", "language": "en",
                                            "segments": [{"start": 0.0, "end": 4.0, "text": "the tours began"}]}))
    bench.rescore(out, refs)
    first = json.loads((out / "a.json").read_text())
    assert first["reference_version"] == 1 and first["scores"]["wer"] == pytest.approx(1 / 4)
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps(["[Narrator]"]))
    assert bench.main(["correct-references", "--references", str(refs), "--labels", str(labels),
                       "--into", str(fixed), "--transcripts", str(out)]) == 0
    assert json.loads((fixed / "changes.json").read_text())["a"][0]["removed"] == ["[Narrator]"]
    assert bench.main(["rescore", "--references", str(fixed), "--out", str(out)]) == 0
    second = json.loads((out / "a.json").read_text())
    assert second["reference_version"] == 2 and second["scores"]["wer"] == 0.0
    assert second["scores_history"][-1]["reference_version"] == 1
    assert second["scores_history"][-1]["scores"]["wer"] == pytest.approx(1 / 4)
    assert json.loads((refs / "a.json").read_text()) == original  # the original reference is kept
    with pytest.raises(SystemExit):
        bench.main(["correct-references", "--references", str(refs), "--labels", str(labels), "--into", str(refs)])


# --- No secret survives in a benchmark record (Codex review of 6fbd83d) -----------------------------

SECRET = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


def test_an_exception_is_described_without_its_message():
    try:
        raise httpx.HTTPStatusError(f"403 for https://www.googleapis.com/youtube/v3/videos?id=x&key={SECRET}",
                                    request=httpx.Request("GET", "https://x"), response=httpx.Response(403))
    except httpx.HTTPStatusError as exc:
        described = bench.describe_exception(exc)
    assert described["type"] == "httpx.HTTPStatusError" and described["code"] is None
    assert described["where"].startswith("test_benchmark_long_video.py:")
    assert SECRET not in json.dumps(described)


@pytest.mark.parametrize("code,kept", [("P0001", "P0001"), ("PGRST116", "PGRST116"), ("unknown_failure", "unknown_failure"),
                                       (SECRET, None), ("key=abc def", None), ("", None)])
def test_only_codes_of_a_known_safe_shape_are_kept(code, kept):
    error = Exception("body: " + SECRET)
    error.code = code
    assert bench.describe_exception(error)["code"] == kept


def test_a_failed_or_broken_video_record_holds_no_message(tmp_path):
    ledger = bench.BudgetLedger(tmp_path / "ledger.json", cap_usd=1.0)
    videos = [{"key": k, "video_id": "abcdefghijk", "language": "en", "duration_seconds": 60} for k in "ab"]

    def leaky(video):
        if video["key"] == "a":
            raise ContentProviderFailure("provider_temporary", transient=True)
        raise RuntimeError(f"provider said: {{'error': 'bad key {SECRET}'}}")

    results = bench.run(videos, tmp_path, tmp_path / "out", ledger, leaky, expected_failures=(ContentProviderFailure,))
    assert [r["status"] for r in results] == ["failed", "error"] and results[0]["code"] == "provider_temporary"
    for path in (tmp_path / "out").glob("*.json"):
        assert SECRET not in path.read_text(encoding="utf-8")
