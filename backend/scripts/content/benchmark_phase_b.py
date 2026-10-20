"""M2.2 long-video benchmark, phase B: one real import and a region near the end, in this process.

Owner approval required to run with --execute; it writes the development database.

What it runs: the production Library import (`LearnerLibraryService.import_video`), the transcript and
learning-preparation worker task bodies, the workspace region choice (`VideoWorkspaceService.save_region`)
and the region-preparation task body, all called directly. Celery is never reached: the broker
publication is replaced by a recorder, so Celery time limits, leases held by a real worker, Beat and
redispatch are NOT exercised (that is phase C). Claims, lease RPCs, claim-fenced writes and every
service are the production ones.

Budget: every outbound HTTP request of the process passes one egress gate installed on
`httpx.HTTPTransport`. Requests to the Gemini API are AI calls: each reserves its model's worst case in
the phase A ledger before it is sent (see benchmark_long_video.py). The Supabase project and the YouTube
Data API `videos` read pass unbudgeted. Anything else is refused before it leaves the process.

Isolation: the cap covers this process only. Work intents are durable rows, so a real worker or Beat
connected to the same database could pick up open work and call AI outside the ledger. The preflight
therefore needs the operator's `--confirm-isolated`, no open work in the whole database and no work
activity in the last hour; a task that reports `not_claimed` fails the run as an isolation breach; and the
run reports `cost_cap_holds = false` if any work of this video is still open at the end.

Data: global content created by the import (video, transcript, segments, Concepts, LearningObjects,
region rows and questions) is shared and is kept. Only the test learner's rows are removed by
`cleanup`, from a manifest written after the preflight passed; IDs whose write outcome was lost are
read back from the database before anything is deleted.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_long_video import (  # noqa: E402  (sibling script, not a package)
    BudgetExhausted,
    BudgetLedger,
    Pricing,
    _write_json,
    describe_exception,
)

AI_HOST = "generativelanguage.googleapis.com"
YOUTUBE_DATA_API = ("www.googleapis.com", "/youtube/v3/videos")
SOFT_TIME_LIMIT_SECONDS = 1500  # Celery soft limit of every content task (worker/tasks.py)
NEAR_END_SECONDS = 120


class EgressRefused(Exception):
    """A request to a host or endpoint the benchmark does not allow; it was not sent."""


# --- Egress gate ------------------------------------------------------------------------------------


def openai_usage_cost(pricing: Pricing, usage: object) -> float | None:
    """Cost of an OpenAI-compatible response, or None when its usage is incomplete (never zero)."""
    if not isinstance(usage, dict):
        return None
    counts = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return None
        counts[key] = value
    output = counts["total_tokens"] - counts["prompt_tokens"]  # includes reasoning tokens when reported apart
    if output < counts["completion_tokens"]:
        return None
    return (counts["prompt_tokens"] * pricing.input_usd_per_million
            + output * pricing.output_usd_per_million) / 1_000_000


@dataclass
class EgressGate:
    ledger: BudgetLedger
    pricing: dict[str, Pricing]
    database_host: str
    passed: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)

    def classify(self, request: httpx.Request) -> tuple[str, str | None]:
        """("ai", model) for a priced Gemini call, ("pass", None) for an allowed free host; else refuses."""
        host, path = request.url.host, request.url.path
        if host == AI_HOST:
            native = re.fullmatch(r"/v1beta/models/([\w.\-]+):generateContent", path)
            if native:
                model = native.group(1)
            elif path == "/v1beta/openai/chat/completions":
                try:
                    model = str(json.loads(request.content or b"{}").get("model", "")).removeprefix("models/")
                except ValueError:
                    model = ""
            else:
                self._refuse(f"{host}{path}")
            if model not in self.pricing:
                self._refuse(f"model {model!r} has no declared price")
            return "ai", model
        if host == self.database_host or (host, path) == YOUTUBE_DATA_API:
            return "pass", None
        self._refuse(host)

    def _refuse(self, what: str):
        self.refused.append(what)
        raise EgressRefused(f"request refused by the benchmark egress gate: {what}")

    def handle(self, send: Callable[[httpx.Request], httpx.Response], request: httpx.Request) -> httpx.Response:
        kind, model = self.classify(request)
        if kind == "pass":
            self.passed.append(request.url.host)
            return send(request)
        pricing = self.pricing[model]
        request_id = self.ledger.reserve(pricing.worst_case_usd, f"{model} {request.url.path}")
        try:
            response = send(request)
            content = response.read()
        except BaseException:
            self.ledger.settle(request_id, None, "transport_error")
            raise
        actual = None
        if response.status_code == 200:
            try:
                payload = json.loads(content)
                actual = (pricing.cost(payload.get("usageMetadata")) if "usageMetadata" in payload
                          else openai_usage_cost(pricing, payload.get("usage")))
            except (ValueError, AttributeError):
                actual = None
        self.ledger.settle(request_id, actual, f"http_{response.status_code}")
        headers = [(name, value) for name, value in response.headers.multi_items()
                   if name.lower() not in {"content-encoding", "content-length", "transfer-encoding"}]
        return httpx.Response(response.status_code, headers=headers, content=content, request=request,
                              extensions=response.extensions)

    def install(self) -> Callable[[], None]:
        """Route every sync httpx transport of this process through the gate and refuse every `requests`
        call (the benchmark path needs none); returns the undo."""
        original = httpx.HTTPTransport.handle_request
        gate = self

        def handle_request(transport, request):
            return gate.handle(lambda r: original(transport, r), request)

        httpx.HTTPTransport.handle_request = handle_request
        undo = [lambda: setattr(httpx.HTTPTransport, "handle_request", original)]
        try:
            from requests.adapters import HTTPAdapter
        except ImportError:
            pass
        else:
            original_send = HTTPAdapter.send

            def refuse(adapter, request, *args, **kwargs):
                url = httpx.URL(request.url)  # host and path only: a query string can carry a key
                gate._refuse(f"requests {url.host}{url.path}")

            HTTPAdapter.send = refuse
            undo.append(lambda: setattr(HTTPAdapter, "send", original_send))
        return lambda: [step() for step in reversed(undo)] and None


# --- Orchestration ----------------------------------------------------------------------------------

TERMINAL_INTENT_STATES = {"completed", "failed"}
SUCCESS = {"transcript": {"ready"}, "learning_preparation": {"ready", "no_content"},
           "region_preparation": {"ready", "no_content"}}
# Silence or music at either end is allowed; a transcript or region further from the source end is not.
EDGE_TOLERANCE_MS = 90_000
MAX_GAP_MS = 180_000
ACTIVITY_WINDOW_MINUTES = 60


class StageRejected(Exception):
    """The call returned, but its business outcome is not a success."""


@dataclass
class Deps:
    """Production collaborators, injected so the flow can be tested offline."""
    environment: str
    database_host: str
    existing_video: Callable[[str], object | None]  # external YouTube id -> v3 video or None
    learner_has_library_item: Callable[[uuid.UUID, str], bool]
    open_intents: Callable[[str | None], list]  # video id, or None for the whole database
    recent_intent_activity: Callable[[int], int]  # intents touched in the last N minutes
    import_video: Callable[[uuid.UUID, str], dict]  # -> {"library_item_id", "video_id"}
    run_task: Callable[[str, str], dict]  # (stage, intent_id) -> task return value
    transcript: Callable[[str], dict]  # video_id -> {"transcript_id", "source", "duration_ms", "segments", "usage"}
    save_region: Callable[[uuid.UUID, str, str, str], None]  # learner, library item, start, end segment ids
    region: Callable[[str], dict]  # region_preparation_id -> row summary
    find_run_rows: Callable[[uuid.UUID, str], dict]  # learner, external id -> ids actually written
    published: list  # intents recorded instead of broker publication, in order
    # Retry mode only.
    video_state: Callable[[str], dict] | None = None  # video id -> processing/learning status
    a26_available: Callable[[], bool] | None = None  # the claimed sense-review RPC exists
    retry_learning: Callable[[uuid.UUID, str], dict] | None = None  # learner, library item -> command


def choose_end_region(segments: list[dict], *, max_segments: int = 40, max_ms: int = 300_000,
                      near_end_ms: int = NEAR_END_SECONDS * 1000) -> tuple[dict, dict]:
    """The last segments of the video: up to ~2 minutes, within the workspace region limits."""
    ordered = sorted(segments, key=lambda s: s["sequence_number"])
    end = ordered[-1]
    start = end
    for candidate in reversed(ordered[:-1]):
        count = end["sequence_number"] - candidate["sequence_number"] + 1
        if count > max_segments or end["end_ms"] - candidate["start_ms"] > max_ms \
                or end["end_ms"] - candidate["start_ms"] > near_end_ms:
            break
        start = candidate
    return start, end


def _next_intent(published: list, stage: str, after: int) -> tuple[object, int]:
    for index in range(after, len(published)):
        if published[index].stage == stage:
            return published[index], index + 1
    raise StageRejected(f"no {stage} work was admitted")


def _task_outcome(stage: str) -> Callable[[dict], str | None]:
    def check(value: dict) -> str | None:
        status = (value or {}).get("status")
        if status in SUCCESS[stage]:
            return None
        if status in {"not_claimed", "stale_claim"}:
            return f"{stage} was {status}: another worker may hold this work (isolation broken)"
        return f"{stage} ended {status!r}"
    return check


def preflight(deps: Deps, *, external_id: str, learner_id: uuid.UUID, expected_database_host: str,
              confirmed_isolated: bool) -> None:
    if deps.environment != "development":
        raise SystemExit("phase B runs only against development")
    if deps.database_host != expected_database_host:
        raise SystemExit(f"database {deps.database_host} is not the expected {expected_database_host}")
    if not confirmed_isolated:
        raise SystemExit("confirm that no Celery worker or Beat is connected to this database (--confirm-isolated)")
    if deps.open_intents(None):
        raise SystemExit("the database has open content work: a worker could act on it during the run")
    if deps.recent_intent_activity(ACTIVITY_WINDOW_MINUTES):
        raise SystemExit(f"content work changed in the last {ACTIVITY_WINDOW_MINUTES} minutes: a worker may be active")
    if deps.existing_video(external_id) is not None:
        raise SystemExit("this video is already in the content catalog: an import would not transcribe it")
    if deps.learner_has_library_item(learner_id, external_id):
        raise SystemExit("the test learner already has this video")


def _execute(*, deps: Deps, ledger: BudgetLedger, learner_id: uuid.UUID, external_id: str, out: Path,
             manifest: dict, body: Callable, clock: Callable[[], float]) -> dict:
    """Run `body(stage, result)`; record every stage, then reconcile, check open work and judge the run."""
    _write_json(out / "manifest.json", manifest)
    result: dict = {"external_id": external_id, "stages": {}}

    def stage(name: str, call: Callable[[], dict], accept: Callable[[dict], str | None] | None = None) -> dict:
        started = clock()
        record = {"seconds": None}
        charged_before = ledger.charged_usd
        result["stages"][name] = record
        try:
            value = call()
            record["value"] = value
            problem = accept(value) if accept else None
            if problem:
                raise StageRejected(problem)
            record["status"] = "ok"
            return value
        except BudgetExhausted as exc:
            record.update(status="budget_stopped", error=str(exc))
            raise
        except StageRejected as exc:
            record.update(status="rejected", error=str(exc))
            raise
        except Exception as exc:
            record.update(status="error", error=describe_exception(exc))
            raise
        finally:
            record["seconds"] = round(clock() - started, 1)
            record["within_soft_time_limit"] = record["seconds"] <= SOFT_TIME_LIMIT_SECONDS
            record["charged_usd"] = round(ledger.charged_usd - charged_before, 6)
            _write_json(out / "result.json", result)

    stopped_by_budget = False
    try:
        body(stage, result)
    except BudgetExhausted:
        stopped_by_budget = True
    except Exception:
        pass  # recorded on its stage; the result file says where it stopped
    finally:
        # An import or admission whose response was lost may still have committed: read what exists.
        found = deps.find_run_rows(learner_id, external_id)
        for key in ("library_item_id", "video_id"):
            if manifest[key] is None and found.get(key):
                manifest[key] = found[key]
                manifest.setdefault("reconciled", []).append(key)
        manifest["region_preparation_ids"] = sorted(set(manifest["region_preparation_ids"])
                                                    | set(found.get("region_preparation_ids", [])))
        _write_json(out / "manifest.json", manifest)
        result["settled"] = ledger.wait_idle(300)
        open_work = deps.open_intents(manifest["video_id"]) if manifest["video_id"] else []
        result["open_intents"] = open_work
        # Open work could be dispatched later by a real worker, outside this ledger.
        result["cost_cap_holds"] = bool(result["settled"]) and not open_work
        result["charged_usd_total"] = round(ledger.charged_usd, 6)
        result["passed"] = (result["cost_cap_holds"] and "region_check" in result["stages"]
                            and all(s.get("status") == "ok" and s.get("within_soft_time_limit")
                                    for s in result["stages"].values()))
        _write_json(out / "result.json", result)
    if stopped_by_budget:
        raise BudgetExhausted("phase B stopped at the budget cap; see result.json")
    return result


def _end_region_steps(stage: Callable, result: dict, deps: Deps, learner_id: uuid.UUID, library_item_id: str,
                      track: dict, cursor: int) -> None:
    """Choose the last ~2 minutes as a study region, prepare it through its task and check it."""
    start, end = choose_end_region(track["segments"])
    result["region_choice"] = {"start_ms": start["start_ms"], "end_ms": end["end_ms"],
                               "segments": end["sequence_number"] - start["sequence_number"] + 1,
                               "duration_ms": track["duration_ms"]}
    stage("region_admission", lambda: deps.save_region(learner_id, library_item_id, start["id"], end["id"]) or {})
    intent, cursor = _next_intent(deps.published, "region_preparation", cursor)
    prepared = stage("region_preparation", lambda: deps.run_task("region_preparation", str(intent.id)),
                     _task_outcome("region_preparation"))
    stage("region_check", lambda: _check_region(deps.region(prepared["region_preparation_id"]), track, start, end))


def run_phase_b(*, deps: Deps, ledger: BudgetLedger, learner_id: uuid.UUID, video_url: str, external_id: str,
                expected_database_host: str, out: Path, confirmed_isolated: bool, prepare_video: bool = True,
                clock: Callable[[], float] = time.monotonic) -> dict:
    """Import one video, prepare it, choose a region near its end and prepare that; save as it goes."""
    preflight(deps, external_id=external_id, learner_id=learner_id, expected_database_host=expected_database_host,
              confirmed_isolated=confirmed_isolated)
    manifest = {"database_host": deps.database_host, "learner_id": str(learner_id), "external_id": external_id,
                "library_item_id": None, "video_id": None, "region_preparation_ids": []}

    def body(stage, result):
        imported = stage("import", lambda: deps.import_video(learner_id, video_url))
        manifest.update(library_item_id=imported["library_item_id"], video_id=imported["video_id"])
        _write_json(out / "manifest.json", manifest)
        cursor = 0
        intent, cursor = _next_intent(deps.published, "transcript", cursor)
        stage("transcript", lambda: deps.run_task("transcript", str(intent.id)), _task_outcome("transcript"))
        track = stage("transcript_check", lambda: _check_transcript(deps.transcript(imported["video_id"])))
        if prepare_video:
            intent, cursor = _next_intent(deps.published, "learning_preparation", cursor)
            stage("video_preparation", lambda: deps.run_task("learning_preparation", str(intent.id)),
                  _task_outcome("learning_preparation"))
        _end_region_steps(stage, result, deps, learner_id, imported["library_item_id"], track, cursor)

    return _execute(deps=deps, ledger=ledger, learner_id=learner_id, external_id=external_id, out=out,
                    manifest=manifest, body=body, clock=clock)


# --- Retry mode: preparation only, on a video already in the catalog --------------------------------

RETRYABLE_PROCESSING = {"transcript_ready", "learning_objects_ready"}


def preflight_retry(deps: Deps, *, external_id: str, learner_id: uuid.UUID, expected_database_host: str,
                    confirmed_isolated: bool) -> dict:
    """Refuse unless the backend would accept `retry_learning` and nothing else can act on the work."""
    if None in (deps.video_state, deps.a26_available, deps.retry_learning):
        raise SystemExit("retry mode needs video_state, a26_available and retry_learning")
    if deps.environment != "development":
        raise SystemExit("phase B runs only against development")
    if deps.database_host != expected_database_host:
        raise SystemExit(f"database {deps.database_host} is not the expected {expected_database_host}")
    if not confirmed_isolated:
        raise SystemExit("confirm that no Celery worker or Beat is connected to this database (--confirm-isolated)")
    if deps.open_intents(None):
        raise SystemExit("the database has open content work: a worker could act on it during the run")
    if deps.recent_intent_activity(ACTIVITY_WINDOW_MINUTES):
        raise SystemExit(f"content work changed in the last {ACTIVITY_WINDOW_MINUTES} minutes: a worker may be active")
    video = deps.existing_video(external_id)
    if video is None:
        raise SystemExit("retry mode needs a video already in the content catalog")
    state = deps.video_state(str(video["id"]))
    if state.get("processing_status") not in RETRYABLE_PROCESSING:
        raise SystemExit(f"the transcript is not ready ({state.get('processing_status')})")
    if state.get("learning_status") != "failed" or state.get("learning_retryable") is not True:
        raise SystemExit(f"learning preparation is not retryable ({state.get('learning_status')}, "
                         f"retryable={state.get('learning_retryable')})")
    if not deps.a26_available():
        raise SystemExit("the A26 claimed sense-review function is missing: apply its migration first")
    if deps.learner_has_library_item(learner_id, external_id):
        raise SystemExit("the test learner already has this video")
    return video


def run_retry(*, deps: Deps, ledger: BudgetLedger, learner_id: uuid.UUID, video_url: str, external_id: str,
              expected_database_host: str, out: Path, confirmed_isolated: bool,
              clock: Callable[[], float] = time.monotonic) -> dict:
    """Re-add an existing video, retry only its preparation through `retry_learning`, then the end region.

    No transcript work runs: re-adding a transcript-ready video creates only the Library association.
    """
    video = preflight_retry(deps, external_id=external_id, learner_id=learner_id,
                            expected_database_host=expected_database_host, confirmed_isolated=confirmed_isolated)
    manifest = {"database_host": deps.database_host, "learner_id": str(learner_id), "external_id": external_id,
                "library_item_id": None, "video_id": str(video["id"]), "region_preparation_ids": [],
                "mode": "retry_preparation"}

    def readded(value):
        if value.get("video_id") != str(video["id"]):
            return "the re-added Library item points at another video"
        if deps.published:
            return f"re-adding admitted work ({[i.stage for i in deps.published]}); expected none"
        return None

    def body(stage, result):
        added = stage("readd", lambda: deps.import_video(learner_id, video_url), readded)
        manifest["library_item_id"] = added["library_item_id"]
        _write_json(out / "manifest.json", manifest)
        stage("retry_admission", lambda: deps.retry_learning(learner_id, added["library_item_id"]),
              lambda value: None if value.get("command_status") == "learning_retry_accepted"
              else f"retry_learning returned {value.get('command_status')!r}")
        intent, cursor = _next_intent(deps.published, "learning_preparation", 0)
        stage("video_preparation", lambda: deps.run_task("learning_preparation", str(intent.id)),
              _task_outcome("learning_preparation"))
        if any(i.stage == "transcript" for i in deps.published):
            raise StageRejected("transcript work was admitted during a preparation-only retry")
        track = stage("transcript_check", lambda: _check_transcript(deps.transcript(str(video["id"]))))
        _end_region_steps(stage, result, deps, learner_id, added["library_item_id"], track, cursor)

    return _execute(deps=deps, ledger=ledger, learner_id=learner_id, external_id=external_id, out=out,
                    manifest=manifest, body=body, clock=clock)


def _check_transcript(track: dict) -> dict:
    segments = sorted(track["segments"], key=lambda s: s["sequence_number"])
    duration = track.get("duration_ms")
    if track.get("source") != "ai" or not segments:
        raise StageRejected("no AI transcript was stored")
    if not isinstance(duration, int) or duration <= 0:
        raise StageRejected("the video has no source duration to check the transcript against")
    gaps = [b["start_ms"] - a["end_ms"] for a, b in zip(segments, segments[1:])]
    summary = {"transcript_id": track["transcript_id"], "segments": segments, "segment_count": len(segments),
               "duration_ms": duration, "first_start_ms": segments[0]["start_ms"],
               "last_end_ms": segments[-1]["end_ms"], "largest_gap_ms": max(gaps, default=0),
               "speech_coverage": round(sum(s["end_ms"] - s["start_ms"] for s in segments) / duration, 3),
               "usage": track.get("usage")}
    if not all(a["start_ms"] <= b["start_ms"] for a, b in zip(segments, segments[1:])):
        raise StageRejected("segments are out of order")
    if summary["first_start_ms"] > EDGE_TOLERANCE_MS or summary["last_end_ms"] < duration - EDGE_TOLERANCE_MS:
        raise StageRejected(f"transcript covers {summary['first_start_ms']}-{summary['last_end_ms']} ms "
                            f"of a {duration} ms video")
    if summary["last_end_ms"] > duration + EDGE_TOLERANCE_MS:
        raise StageRejected("transcript ends after the video")
    if summary["largest_gap_ms"] > MAX_GAP_MS:
        raise StageRejected(f"a {summary['largest_gap_ms']} ms gap inside the transcript")
    return summary


def _check_region(region: dict, track: dict, start: dict, end: dict) -> dict:
    if region.get("status") not in SUCCESS["region_preparation"]:
        raise StageRejected(f"region preparation ended {region.get('status')}")
    if (region.get("start_segment_id"), region.get("end_segment_id")) != (start["id"], end["id"]):
        raise StageRejected("the prepared region is not the one chosen near the end")
    duration = track["duration_ms"]
    if end["end_ms"] < duration - EDGE_TOLERANCE_MS \
            or start["start_ms"] < duration - NEAR_END_SECONDS * 1000 - EDGE_TOLERANCE_MS:
        raise StageRejected(f"region {start['start_ms']}-{end['end_ms']} ms is not near the end of {duration} ms")
    # Occurrences of the video's own (first-segments) preparation also exist; count only the region's.
    inside = {s["id"] for s in track["segments"] if start["sequence_number"] <= s["sequence_number"] <= end["sequence_number"]}
    in_region = sum(1 for segment_id in region.get("learning_object_segment_ids", []) if segment_id in inside)
    if region["status"] == "ready" and not 0 < region.get("usable_count", 0) <= in_region:
        raise StageRejected(f"ready region reports {region.get('usable_count')} usable but {in_region} occurrences inside")
    return {key: region.get(key) for key in ("status", "usable_count", "questions_status")} | {
        "learning_objects_in_region": in_region}


# --- Cleanup ----------------------------------------------------------------------------------------


def cleanup(manifest: dict, *, database_host: str, learner_id: uuid.UUID,
            delete: Callable[[str, dict], int], find_run_rows: Callable[[uuid.UUID, str], dict]) -> dict:
    """Remove only the test learner's rows of this run; shared content is never deleted.

    IDs missing from the manifest (a write whose response was lost) are first read back from the
    database by learner and video. Deleting the Library association cascades to its workspace and
    practice events; the learner's region-preparation requests are keyed by region, so they go explicitly.
    """
    if manifest.get("database_host") != database_host:
        raise SystemExit("manifest belongs to another database")
    if manifest.get("learner_id") != str(learner_id):
        raise SystemExit("manifest belongs to another learner")
    found = find_run_rows(learner_id, manifest["external_id"])
    library_item_id = manifest.get("library_item_id") or found.get("library_item_id")
    video_id = manifest.get("video_id") or found.get("video_id")
    regions = sorted(set(manifest.get("region_preparation_ids") or []) | set(found.get("region_preparation_ids") or []))
    removed = {"learner_region_preparation_requests": 0}
    for region_id in regions:
        removed["learner_region_preparation_requests"] += delete(
            "learner_region_preparation_requests", {"user_id": str(learner_id), "region_preparation_id": region_id})
    if library_item_id:
        removed["learner_videos"] = delete("learner_videos", {"id": library_item_id, "user_id": str(learner_id)})
    if video_id:
        removed["learner_new_video_imports"] = delete("learner_new_video_imports",
                                                      {"video_id": video_id, "user_id": str(learner_id)})
    removed["reconciled"] = [key for key, value in (("library_item_id", library_item_id), ("video_id", video_id))
                             if value and not manifest.get(key)]
    return removed


# --- Diagnostics ------------------------------------------------------------------------------------


def recording_classifier(classify: Callable, sink: list) -> Callable:
    """Wrap the worker's failure classifier: record each failure's exception chain for the benchmark.

    The tasks deliberately persist only a failure code. The harness keeps, in its own result file, each
    exception's type, a code of a known safe shape and where it was raised (`describe_exception`), so an
    `unknown_failure` can be traced. Messages are never kept: they can carry URLs, keys or provider bodies.
    """
    def classify_and_record(error):
        failure = classify(error)
        chain, current, seen = [], error, set()
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            chain.append(describe_exception(current))
            current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
        sink.append({"failure_code": failure.code, "failure_class": failure.category.value, "chain": chain})
        return failure
    return classify_and_record


def log_to_file(path: Path) -> None:
    """Backend logs of this process go to a file. The httpx request logger stays off: the YouTube Data API
    key travels in the request URL, and request lines would write it to disk."""
    import logging

    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "openai", "hpack"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# --- Production wiring (only with --execute or cleanup) ---------------------------------------------


def _production_deps(published: list, failures: list | None = None) -> Deps:  # pragma: no cover
    from datetime import UTC, datetime, timedelta
    from urllib.parse import urlparse

    from app.bootstrap.wiring.content import get_learner_library_service, get_video_workspace_service
    from app.modules.content.application.workspace import StudyRegionRequest
    from app.modules.content.worker import dispatch, tasks
    from app.modules.identity.contracts import CurrentUser
    from app.platform.config import settings
    from app.platform.supabase import supabase_service

    def record(intent):
        published.append(intent)
        return f"benchmark-{intent.id}"

    dispatch._publish = record  # PostgreSQL still records the dispatch; nothing reaches a broker
    if failures is not None:
        tasks.classify_content_failure = recording_classifier(tasks.classify_content_failure, failures)
    v3 = supabase_service.schema("v3")

    def existing_video(external_id):
        rows = v3.table("videos").select("id,duration_ms").eq("external_video_id", external_id).limit(1).execute().data
        return rows[0] if rows else None

    def find_run_rows(learner_id, external_id):
        video = existing_video(external_id)
        if video is None:
            return {}
        items = (v3.table("learner_videos").select("id").eq("user_id", str(learner_id))
                 .eq("video_id", video["id"]).limit(1).execute().data)
        regions = [row["id"] for row in v3.table("video_region_preparations").select("id")
                   .eq("video_id", video["id"]).execute().data]
        requested = [row["region_preparation_id"] for row in (
            v3.table("learner_region_preparation_requests").select("region_preparation_id")
            .eq("user_id", str(learner_id)).in_("region_preparation_id", regions).execute().data if regions else [])]
        return {"video_id": video["id"], "library_item_id": items[0]["id"] if items else None,
                "region_preparation_ids": requested}

    def learner_has(learner_id, external_id):
        return bool(find_run_rows(learner_id, external_id).get("library_item_id"))

    def open_intents(video_id):
        query = v3.table("video_work_intents").select("id,video_id,stage,state").not_.in_(
            "state", sorted(TERMINAL_INTENT_STATES))
        return (query.eq("video_id", video_id) if video_id else query).execute().data

    def recent_intent_activity(minutes):
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()
        return len(v3.table("video_work_intents").select("id").gte("updated_at", since).execute().data)

    def import_video(learner_id, url):
        response = get_learner_library_service().import_video(CurrentUser(id=learner_id), url)
        return {"library_item_id": str(response.item.library_item_id), "video_id": str(response.item.video_id)}

    def run_task(stage, intent_id):
        task = {"transcript": tasks.process_prepared_video_v3, "learning_preparation": tasks.prepare_video_learning_content,
                "region_preparation": tasks.prepare_video_region}[stage]
        return task.run(intent_id)

    def transcript(video_id):
        video = v3.table("videos").select("duration_ms").eq("id", video_id).limit(1).execute().data[0]
        track = (v3.table("video_transcripts").select("id,source,is_original,provider_metadata")
                 .eq("video_id", video_id).eq("is_original", True).limit(1).execute().data)[0]
        rows, start = [], 0
        while True:
            page = (v3.table("transcript_segments").select("id,sequence_number,start_ms,end_ms")
                    .eq("transcript_id", track["id"]).order("sequence_number").range(start, start + 999).execute().data)
            rows += page
            if len(page) < 1000:
                break
            start += 1000
        return {"transcript_id": track["id"], "source": track["source"], "duration_ms": video["duration_ms"],
                "segments": rows, "usage": (track.get("provider_metadata") or {}).get("usage")}

    def save_region(learner_id, library_item_id, start_id, end_id):
        get_video_workspace_service().save_region(
            CurrentUser(id=learner_id), uuid.UUID(library_item_id),
            StudyRegionRequest(start_segment_id=uuid.UUID(start_id), end_segment_id=uuid.UUID(end_id)))

    def region(region_id):
        row = (v3.table("video_region_preparations").select("*").eq("id", region_id).limit(1).execute().data)[0]
        objects = (v3.table("learning_objects").select("transcript_segment_id")
                   .eq("video_id", row["video_id"]).execute().data)
        return {**row, "learning_object_segment_ids": [o["transcript_segment_id"] for o in objects]}

    def video_state(video_id):
        return (v3.table("videos").select("processing_status,learning_status,learning_retryable")
                .eq("id", video_id).limit(1).execute().data)[0]

    def a26_available():
        # Read-only probe: random IDs make the claim lock refuse (DL001) before anything is touched;
        # a missing function is a PostgREST "not found" instead.
        try:
            v3.rpc("record_claimed_sense_review", {
                "p_intent_id": str(uuid.uuid4()), "p_claim_token": str(uuid.uuid4()), "p_claim_epoch": 1,
                "p_learning_object_id": str(uuid.uuid4()), "p_target_language_code": "vi", "p_review": {}}).execute()
        except Exception as exc:
            return str(getattr(exc, "code", "")) == "DL001"
        return False

    def retry_learning(learner_id, library_item_id):
        response = get_learner_library_service().retry_learning(CurrentUser(id=learner_id), uuid.UUID(library_item_id))
        return {"command_status": response.command_status, "library_item_id": str(response.item.library_item_id)}

    return Deps(environment=settings.ENVIRONMENT, database_host=urlparse(settings.SUPABASE_URL).netloc,
                existing_video=existing_video, learner_has_library_item=learner_has, open_intents=open_intents,
                recent_intent_activity=recent_intent_activity, import_video=import_video, run_task=run_task,
                transcript=transcript, save_region=save_region, region=region, find_run_rows=find_run_rows,
                published=published, video_state=video_state, a26_available=a26_available,
                retry_learning=retry_learning)


def _apply_benchmark_environment(max_video_seconds: int, transcription_model: str) -> None:
    """Settings for this process only (ADR-016 amendment: up to 3600 s on development for the benchmark)."""
    import os

    os.environ.update({"CONTENT_TRANSCRIPT_SOURCE": "gemini_youtube", "AI_TRANSCRIPTION_MODEL": transcription_model,
                       "CONTENT_MAX_VIDEO_SECONDS": str(max_video_seconds), "CONTENT_TRANSCRIPTION_LANGUAGES": "en"})
    # The key comes from the environment or the git-ignored backend/.env, like every other backend key;
    # never from the command line, and its value is never printed.
    try:
        from app.platform.config import settings  # validates the Gemini source, including the key
    except ValueError:  # pydantic's ValidationError; its text echoes settings input, so it is not printed
        raise SystemExit("settings refused the benchmark source: set YOUTUBE_DATA_API_KEY in the environment or "
                         "backend/.env (not on the command line)") from None
    if not settings.YOUTUBE_DATA_API_KEY:
        raise SystemExit("set YOUTUBE_DATA_API_KEY in the environment or backend/.env (not on the command line)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M2.2 long-video benchmark phase B")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--video-url", required=True)
    run.add_argument("--learner-id", type=uuid.UUID, required=True)
    run.add_argument("--expected-database-host", required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--cap-usd", type=float, required=True)
    run.add_argument("--transcription-model", required=True)
    run.add_argument("--preparation-model", required=True)
    for model in ("transcription", "preparation"):
        run.add_argument(f"--{model}-input-usd-per-million", type=float, required=True)
        run.add_argument(f"--{model}-output-usd-per-million", type=float, required=True)
        run.add_argument(f"--{model}-max-input-tokens", type=int, required=True)
        run.add_argument(f"--{model}-max-output-tokens", type=int, required=True)
    run.add_argument("--max-video-seconds", type=int, default=3600)
    run.add_argument("--skip-video-preparation", action="store_true")
    run.add_argument("--confirm-isolated", action="store_true",
                     help="the operator states that no Celery worker or Beat is connected to this database")
    run.add_argument("--execute", action="store_true", help="write the development database and call Gemini")
    retry = sub.add_parser("retry", help="retry only the preparation of a video already in the catalog")
    retry.add_argument("--video-url", required=True)
    retry.add_argument("--learner-id", type=uuid.UUID, required=True)
    retry.add_argument("--expected-database-host", required=True)
    retry.add_argument("--out", type=Path, required=True)
    retry.add_argument("--cap-usd", type=float, required=True)
    retry.add_argument("--preparation-model", required=True)
    retry.add_argument("--preparation-input-usd-per-million", type=float, required=True)
    retry.add_argument("--preparation-output-usd-per-million", type=float, required=True)
    retry.add_argument("--preparation-max-input-tokens", type=int, required=True)
    retry.add_argument("--preparation-max-output-tokens", type=int, required=True)
    retry.add_argument("--confirm-isolated", action="store_true",
                       help="the operator states that no Celery worker or Beat is connected to this database")
    retry.add_argument("--execute", action="store_true", help="write the development database and call Gemini")
    clean = sub.add_parser("cleanup")
    clean.add_argument("--out", type=Path, required=True)
    clean.add_argument("--learner-id", type=uuid.UUID, required=True)
    args = parser.parse_args(argv)

    if args.command == "cleanup":  # pragma: no cover - needs the real database
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from urllib.parse import urlparse

        from app.platform.config import settings
        from app.platform.supabase import supabase_service

        def delete(table, match):
            query = supabase_service.schema("v3").table(table).delete()
            for column, value in match.items():
                query = query.eq(column, value)
            return len(query.execute().data or [])

        manifest = json.loads((args.out / "manifest.json").read_text(encoding="utf-8"))
        deps = _production_deps([])
        print(cleanup(manifest, database_host=urlparse(settings.SUPABASE_URL).netloc, learner_id=args.learner_id,
                      delete=delete, find_run_rows=deps.find_run_rows))
        return 0

    if Path(args.out).resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("--out must be outside the repository")
    match = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", args.video_url)
    if not match:
        parser.error("--video-url must be a YouTube watch URL")
    if args.command == "retry":
        return _main_retry(args, parser, match)
    pricing = {}
    for model in ("transcription", "preparation"):
        pricing[getattr(args, f"{model}_model")] = Pricing(
            getattr(args, f"{model}_input_usd_per_million"), getattr(args, f"{model}_output_usd_per_million"),
            getattr(args, f"{model}_max_input_tokens"), getattr(args, f"{model}_max_output_tokens"))
    for model, price in pricing.items():
        print(f"{model}: reservation {price.worst_case_usd:.4f} USD per request")
    print(f"cap {args.cap_usd:.2f} USD; video {match.group(1)}; database {args.expected_database_host}")
    if not args.execute:
        print("dry run: nothing written, no request sent")
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # pragma: no cover
    _apply_benchmark_environment(args.max_video_seconds, args.transcription_model)  # pragma: no cover
    log_to_file(args.out / "backend.log")  # pragma: no cover
    published: list = []  # pragma: no cover
    failures: list = []  # pragma: no cover
    deps = _production_deps(published, failures)  # pragma: no cover
    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)  # pragma: no cover
    gate = EgressGate(ledger, pricing, deps.database_host)  # pragma: no cover
    undo = gate.install()  # pragma: no cover
    try:  # pragma: no cover
        result = run_phase_b(deps=deps, ledger=ledger, learner_id=args.learner_id, video_url=args.video_url,
                             external_id=match.group(1), expected_database_host=args.expected_database_host,
                             out=args.out, confirmed_isolated=args.confirm_isolated,
                             prepare_video=not args.skip_video_preparation)
    finally:  # pragma: no cover
        undo()
        saved = json.loads((args.out / "result.json").read_text(encoding="utf-8")) \
            if (args.out / "result.json").exists() else {}
        saved.update(classified_failures=failures, egress_refused=gate.refused)
        _write_json(args.out / "result.json", saved)
        result = saved
    print(json.dumps({k: v for k, v in result.items() if k != "stages"}, indent=1))  # pragma: no cover
    return 0 if result["passed"] else 1  # pragma: no cover


def _main_retry(args, parser, match) -> int:
    # Only the preparation model is priced: any transcription request is refused by the egress gate.
    pricing = {args.preparation_model: Pricing(args.preparation_input_usd_per_million,
                                               args.preparation_output_usd_per_million,
                                               args.preparation_max_input_tokens, args.preparation_max_output_tokens)}
    print(f"{args.preparation_model}: reservation {pricing[args.preparation_model].worst_case_usd:.4f} USD per request")
    print(f"cap {args.cap_usd:.2f} USD; retry preparation of {match.group(1)}; database {args.expected_database_host}")
    if not args.execute:
        print("dry run: nothing written, no request sent")
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # pragma: no cover
    log_to_file(args.out / "backend.log")  # pragma: no cover
    published: list = []  # pragma: no cover
    failures: list = []  # pragma: no cover
    deps = _production_deps(published, failures)  # pragma: no cover
    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)  # pragma: no cover
    gate = EgressGate(ledger, pricing, deps.database_host)  # pragma: no cover
    undo = gate.install()  # pragma: no cover
    try:  # pragma: no cover
        result = run_retry(deps=deps, ledger=ledger, learner_id=args.learner_id, video_url=args.video_url,
                           external_id=match.group(1), expected_database_host=args.expected_database_host,
                           out=args.out, confirmed_isolated=args.confirm_isolated)
    finally:  # pragma: no cover
        undo()
        saved = json.loads((args.out / "result.json").read_text(encoding="utf-8")) \
            if (args.out / "result.json").exists() else {}
        saved.update(classified_failures=failures, egress_refused=gate.refused)
        _write_json(args.out / "result.json", saved)
        result = saved
    print(json.dumps({k: v for k, v in result.items() if k != "stages"}, indent=1))  # pragma: no cover
    return 0 if result.get("passed") else 1  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
