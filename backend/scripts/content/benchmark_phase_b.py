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

Data: global content created by the import (video, transcript, segments, Concepts, LearningObjects,
region rows and questions) is shared and is kept. Only the test learner's rows are removed by
`cleanup`, from a manifest written after the preflight passed.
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
                gate._refuse(f"requests {request.url}")

            HTTPAdapter.send = refuse
            undo.append(lambda: setattr(HTTPAdapter, "send", original_send))
        return lambda: [step() for step in reversed(undo)] and None


# --- Orchestration ----------------------------------------------------------------------------------


@dataclass
class Deps:
    """Production collaborators, injected so the flow can be tested offline."""
    environment: str
    database_host: str
    existing_video: Callable[[str], object | None]  # external YouTube id -> v3 video or None
    learner_has_library_item: Callable[[uuid.UUID, str], bool]
    import_video: Callable[[uuid.UUID, str], dict]  # -> {"library_item_id", "video_id"}
    run_task: Callable[[str, str], dict]  # (stage, intent_id) -> task return value
    transcript: Callable[[str], dict]  # video_id -> {"transcript_id", "source", "segments": [...], "usage"}
    save_region: Callable[[uuid.UUID, str, str, str], None]  # learner, library item, start, end segment ids
    region: Callable[[str], dict]  # region_preparation_id -> row summary
    published: list  # intents recorded instead of broker publication, in order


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
    raise RuntimeError(f"no {stage} work was admitted")


def run_phase_b(*, deps: Deps, ledger: BudgetLedger, learner_id: uuid.UUID, video_url: str, external_id: str,
                expected_database_host: str, out: Path, prepare_video: bool = True,
                clock: Callable[[], float] = time.monotonic) -> dict:
    """Import one video, prepare it, choose a region near its end and prepare that; save as it goes."""
    if deps.environment != "development":
        raise SystemExit("phase B runs only against development")
    if deps.database_host != expected_database_host:
        raise SystemExit(f"database {deps.database_host} is not the expected {expected_database_host}")
    if deps.existing_video(external_id) is not None:
        raise SystemExit("this video is already in the content catalog: an import would not transcribe it")
    if deps.learner_has_library_item(learner_id, external_id):
        raise SystemExit("the test learner already has this video")

    manifest = {"database_host": deps.database_host, "learner_id": str(learner_id), "external_id": external_id,
                "library_item_id": None, "video_id": None}
    _write_json(out / "manifest.json", manifest)
    result: dict = {"external_id": external_id, "stages": {}}

    def stage(name: str, call: Callable[[], dict]) -> dict:
        started = clock()
        record = {"seconds": None, "charged_usd_before": round(ledger.charged_usd, 6)}
        result["stages"][name] = record
        try:
            value = call()
            record.update(status="ok", value=value)
            return value
        except BudgetExhausted as exc:
            record.update(status="budget_stopped", error=str(exc))
            raise
        except Exception as exc:
            record.update(status="error", error=f"{type(exc).__name__}: {exc}"[:300])
            raise
        finally:
            record["seconds"] = round(clock() - started, 1)
            record["within_soft_time_limit"] = record["seconds"] <= SOFT_TIME_LIMIT_SECONDS
            record["charged_usd"] = round(ledger.charged_usd - record.pop("charged_usd_before"), 6)
            _write_json(out / "result.json", result)

    try:
        imported = stage("import", lambda: deps.import_video(learner_id, video_url))
        manifest.update(library_item_id=imported["library_item_id"], video_id=imported["video_id"])
        _write_json(out / "manifest.json", manifest)
        cursor = 0
        intent, cursor = _next_intent(deps.published, "transcript", cursor)
        transcribed = stage("transcript", lambda: deps.run_task("transcript", str(intent.id)))
        if transcribed.get("status") != "ready":
            raise RuntimeError(f"transcript stage ended {transcribed.get('status')}")
        track = stage("transcript_check", lambda: _check_transcript(deps.transcript(imported["video_id"])))
        if prepare_video:
            intent, cursor = _next_intent(deps.published, "learning_preparation", cursor)
            stage("video_preparation", lambda: deps.run_task("learning_preparation", str(intent.id)))
        start, end = choose_end_region(track["segments"])
        result["region_choice"] = {"start_ms": start["start_ms"], "end_ms": end["end_ms"],
                                   "segments": end["sequence_number"] - start["sequence_number"] + 1}
        stage("region_admission", lambda: deps.save_region(learner_id, imported["library_item_id"],
                                                           start["id"], end["id"]) or {})
        intent, cursor = _next_intent(deps.published, "region_preparation", cursor)
        prepared = stage("region_preparation", lambda: deps.run_task("region_preparation", str(intent.id)))
        stage("region_check", lambda: _check_region(deps.region(prepared["region_preparation_id"]),
                                                    track, start, end))
    except (BudgetExhausted, SystemExit):
        raise
    except Exception:
        pass  # recorded on its stage; the result file says where it stopped
    finally:
        result["settled"] = ledger.wait_idle(300)
        result["charged_usd_total"] = round(ledger.charged_usd, 6)
        result["passed"] = all(s.get("status") == "ok" and s.get("within_soft_time_limit")
                               for s in result["stages"].values()) and "region_check" in result["stages"]
        _write_json(out / "result.json", result)
    return result


def _check_transcript(track: dict) -> dict:
    segments = sorted(track["segments"], key=lambda s: s["sequence_number"])
    if track.get("source") != "ai" or not segments:
        raise RuntimeError("no AI transcript was stored")
    gaps = [b["start_ms"] - a["end_ms"] for a, b in zip(segments, segments[1:])]
    return {"transcript_id": track["transcript_id"], "segments": segments, "segment_count": len(segments),
            "last_end_ms": segments[-1]["end_ms"], "largest_gap_ms": max(gaps, default=0),
            "ordered": all(a["start_ms"] <= b["start_ms"] for a, b in zip(segments, segments[1:])),
            "usage": track.get("usage")}


def _check_region(region: dict, track: dict, start: dict, end: dict) -> dict:
    if region.get("status") not in {"ready", "no_content"}:
        raise RuntimeError(f"region preparation ended {region.get('status')}")
    if (region.get("start_segment_id"), region.get("end_segment_id")) != (start["id"], end["id"]):
        raise RuntimeError("the prepared region is not the one chosen near the end")
    # Occurrences of the video's own (first-segments) preparation also exist; count only the region's.
    inside = {s["id"] for s in track["segments"] if start["sequence_number"] <= s["sequence_number"] <= end["sequence_number"]}
    in_region = sum(1 for segment_id in region.get("learning_object_segment_ids", []) if segment_id in inside)
    if region["status"] == "ready" and not 0 < region.get("usable_count", 0) <= in_region:
        raise RuntimeError(f"ready region reports {region.get('usable_count')} usable but {in_region} occurrences inside")
    return {key: region.get(key) for key in ("status", "usable_count", "questions_status")} | {
        "learning_objects_in_region": in_region}


# --- Cleanup ----------------------------------------------------------------------------------------


def cleanup(manifest: dict, *, database_host: str, learner_id: uuid.UUID,
            delete: Callable[[str, dict], int]) -> dict[str, int]:
    """Remove only the test learner's rows of this run; shared content is never deleted.

    Deleting the Library association cascades to its workspace and practice events.
    """
    if manifest.get("database_host") != database_host:
        raise SystemExit("manifest belongs to another database")
    if manifest.get("learner_id") != str(learner_id):
        raise SystemExit("manifest belongs to another learner")
    removed = {}
    if manifest.get("library_item_id"):
        removed["learner_videos"] = delete("learner_videos", {"id": manifest["library_item_id"],
                                                              "user_id": str(learner_id)})
    if manifest.get("video_id"):
        removed["learner_new_video_imports"] = delete("learner_new_video_imports",
                                                      {"video_id": manifest["video_id"], "user_id": str(learner_id)})
    return removed


# --- Production wiring (only with --execute or cleanup) ---------------------------------------------


def _production_deps(published: list) -> Deps:  # pragma: no cover - needs the real database and keys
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
    v3 = supabase_service.schema("v3")

    def existing_video(external_id):
        rows = v3.table("videos").select("id").eq("external_video_id", external_id).limit(1).execute().data
        return rows[0] if rows else None

    def learner_has(learner_id, external_id):
        video = existing_video(external_id)
        if video is None:
            return False
        return bool(v3.table("learner_videos").select("id").eq("user_id", str(learner_id))
                    .eq("video_id", video["id"]).limit(1).execute().data)

    def import_video(learner_id, url):
        response = get_learner_library_service().import_video(CurrentUser(id=learner_id), url)
        return {"library_item_id": str(response.item.library_item_id), "video_id": str(response.item.video_id)}

    def run_task(stage, intent_id):
        task = {"transcript": tasks.process_prepared_video_v3, "learning_preparation": tasks.prepare_video_learning_content,
                "region_preparation": tasks.prepare_video_region}[stage]
        return task.run(intent_id)

    def transcript(video_id):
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
        return {"transcript_id": track["id"], "source": track["source"], "segments": rows,
                "usage": (track.get("provider_metadata") or {}).get("usage")}

    def save_region(learner_id, library_item_id, start_id, end_id):
        get_video_workspace_service().save_region(
            CurrentUser(id=learner_id), uuid.UUID(library_item_id),
            StudyRegionRequest(start_segment_id=uuid.UUID(start_id), end_segment_id=uuid.UUID(end_id)))

    def region(region_id):
        row = (v3.table("video_region_preparations").select("*").eq("id", region_id).limit(1).execute().data)[0]
        objects = (v3.table("learning_objects").select("transcript_segment_id")
                   .eq("video_id", row["video_id"]).execute().data)
        return {**row, "learning_object_segment_ids": [o["transcript_segment_id"] for o in objects]}

    return Deps(environment=settings.ENVIRONMENT, database_host=urlparse(settings.SUPABASE_URL).netloc,
                existing_video=existing_video, learner_has_library_item=learner_has, import_video=import_video,
                run_task=run_task, transcript=transcript, save_region=save_region, region=region,
                published=published)


def _apply_benchmark_environment(max_video_seconds: int, transcription_model: str) -> None:
    """Settings for this process only (ADR-016 amendment: up to 3600 s on development for the benchmark)."""
    import os

    os.environ.update({"CONTENT_TRANSCRIPT_SOURCE": "gemini_youtube", "AI_TRANSCRIPTION_MODEL": transcription_model,
                       "CONTENT_MAX_VIDEO_SECONDS": str(max_video_seconds), "CONTENT_TRANSCRIPTION_LANGUAGES": "en"})
    if not os.environ.get("YOUTUBE_DATA_API_KEY"):
        raise SystemExit("set YOUTUBE_DATA_API_KEY in the environment (not on the command line)")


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
    run.add_argument("--execute", action="store_true", help="write the development database and call Gemini")
    clean = sub.add_parser("cleanup")
    clean.add_argument("--out", type=Path, required=True)
    clean.add_argument("--learner-id", type=uuid.UUID, required=True)
    args = parser.parse_args(argv)

    if args.command == "cleanup":  # pragma: no cover - needs the real database
        from urllib.parse import urlparse

        from app.platform.config import settings
        from app.platform.supabase import supabase_service

        def delete(table, match):
            query = supabase_service.schema("v3").table(table).delete()
            for column, value in match.items():
                query = query.eq(column, value)
            return len(query.execute().data or [])

        manifest = json.loads((args.out / "manifest.json").read_text(encoding="utf-8"))
        print(cleanup(manifest, database_host=urlparse(settings.SUPABASE_URL).netloc,
                      learner_id=args.learner_id, delete=delete))
        return 0

    if Path(args.out).resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("--out must be outside the repository")
    match = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", args.video_url)
    if not match:
        parser.error("--video-url must be a YouTube watch URL")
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

    _apply_benchmark_environment(args.max_video_seconds, args.transcription_model)  # pragma: no cover
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # pragma: no cover
    published: list = []  # pragma: no cover
    deps = _production_deps(published)  # pragma: no cover
    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)  # pragma: no cover
    undo = EgressGate(ledger, pricing, deps.database_host).install()  # pragma: no cover
    try:  # pragma: no cover
        result = run_phase_b(deps=deps, ledger=ledger, learner_id=args.learner_id, video_url=args.video_url,
                             external_id=match.group(1), expected_database_host=args.expected_database_host,
                             out=args.out, prepare_video=not args.skip_video_preparation)
    finally:  # pragma: no cover
        undo()
    print(json.dumps({k: v for k, v in result.items() if k != "stages"}, indent=1))  # pragma: no cover
    return 0 if result["passed"] else 1  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
