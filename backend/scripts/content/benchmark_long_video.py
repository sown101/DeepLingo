"""M2.2 part 3: long-video transcription benchmark (ADR-016 amendment 2026-10-20). Owner approval required to run.

Phase A only: it calls the production `GeminiYouTubeTranscriber` directly and never writes a database.
Results and the budget ledger are local JSON files (keep them outside the repository).

Budget: every HTTP request, retries included, first reserves its worst-case cost in a persisted ledger.
A request whose reservation would push charged + outstanding reservations past the cap is never sent,
so parallel requests in flight count too. A request is charged its actual cost from `usageMetadata`;
when the cost is unknown (no usage, non-200, network error, process crash) the full reservation stays
charged, never zero. An actual cost above its reservation means the bound was wrong: the ledger halts.

The cap holds only if the per-request bounds are true: `--max-input-tokens` must cover one clip and the
prompt, and `--max-output-tokens` the model's output limit including thinking tokens.

usage (dry run, no request): benchmark_long_video.py --videos videos.json --references refs/ --out out/
      --cap-usd 8 --input-usd-per-million X --output-usd-per-million Y --max-input-tokens N --max-output-tokens M
add --execute to call Gemini (needs GEMINI_API_KEY and AI_TRANSCRIPTION_MODEL in backend settings).

videos.json: [{"key": "en-60", "video_id": "<11 chars>", "language": "en", "duration_seconds": 3540}]
references/<key>.json: {"segments": [{"start": 1.2, "end": 3.4, "text": "..."}]}
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time
import traceback
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

LOCAL_WINDOW_SECONDS = 3.0
# 1: first live run (a lone quote mark counted as a word). 2: quote marks at a word's edge are not part of it.
SCORER_VERSION = 2


# Codes that are safe to keep: SQLSTATE, PostgREST codes and the backend's snake_case failure codes.
_SAFE_CODE = re.compile(r"[0-9A-Z]{5}|PGRST\d{3}|[a-z][a-z0-9_]{2,40}")


def describe_exception(exc: BaseException) -> dict:
    """What a benchmark may keep about an exception: its type, a code of a known safe shape, and where it
    was raised. Never its message, a response body, a URL or local variables: those can carry keys."""
    code = str(getattr(exc, "code", "") or "")
    frames = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ else []
    ours = [f for f in frames if "/app/" in f.filename.replace("\\", "/") or "/scripts/" in f.filename.replace("\\", "/")]
    frame = (ours or frames or [None])[-1]
    where = None
    if frame is not None:
        path = frame.filename.replace("\\", "/")
        for marker in ("/app/", "/scripts/"):
            if marker in path:
                path = path[path.rindex(marker) + 1:]
                break
        else:
            path = path.rsplit("/", 1)[-1]
        where = f"{path}:{frame.lineno} in {frame.name}"
    return {"type": f"{type(exc).__module__}.{type(exc).__qualname__}",
            "code": code if _SAFE_CODE.fullmatch(code) else None, "where": where}


class BudgetExhausted(Exception):
    """The next request does not fit in the cap; it was not sent."""


class BudgetHalted(BudgetExhausted):
    """A request cost more than its reservation, so the bounds are wrong; nothing more is sent."""


# --- Budget ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pricing:
    input_usd_per_million: float
    output_usd_per_million: float
    max_input_tokens: int
    max_output_tokens: int

    def __post_init__(self):
        if not all(_positive(value) for value in (self.input_usd_per_million, self.output_usd_per_million)) \
                or not all(isinstance(n, int) and n > 0 for n in (self.max_input_tokens, self.max_output_tokens)):
            raise ValueError("prices must be finite and positive; token bounds positive integers")

    @property
    def worst_case_usd(self) -> float:
        return (self.max_input_tokens * self.input_usd_per_million
                + self.max_output_tokens * self.output_usd_per_million) / 1_000_000

    def cost(self, usage: object) -> float | None:
        """Actual cost of one response, or None when its usage is incomplete (never counted as zero).

        Billed output is `totalTokenCount - promptTokenCount`, which covers candidates and thinking
        whether or not `thoughtsTokenCount` is reported. Every count must be a non-negative integer and
        consistent with the total; anything else leaves the whole reservation charged.
        """
        if not isinstance(usage, dict):
            return None
        counts = {}
        for key in ("promptTokenCount", "candidatesTokenCount", "totalTokenCount", "thoughtsTokenCount"):
            value = usage.get(key)
            if value is None and key == "thoughtsTokenCount" and key not in usage:
                value = 0  # omitted when the model did not think; the total still bounds it
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return None
            counts[key] = value
        output = counts["totalTokenCount"] - counts["promptTokenCount"]
        if output < counts["candidatesTokenCount"] + counts["thoughtsTokenCount"]:
            return None
        return (counts["promptTokenCount"] * self.input_usd_per_million
                + output * self.output_usd_per_million) / 1_000_000


def _positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


class BudgetLedger:
    """Persisted, thread-safe spend: charged amounts plus reservations of requests in flight."""

    def __init__(self, path: Path, cap_usd: float):
        if not _positive(cap_usd):
            raise ValueError("cap must be finite and positive")
        self.path = Path(path)
        self._lock = threading.Condition()
        self.cap_usd = cap_usd
        self.charged_usd = 0.0
        self.halted: str | None = None
        self.reservations: dict[str, float] = {}
        self.entries: list[dict] = []
        if self.path.exists():
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if float(state["cap_usd"]) != cap_usd:
                raise ValueError("cap differs from the ledger being resumed")
            self.charged_usd = float(state["charged_usd"])
            if not math.isfinite(self.charged_usd) or self.charged_usd < 0:
                raise ValueError("ledger total is not a finite amount")
            self.halted = state.get("halted")
            self.entries = list(state.get("entries", []))
            # A reservation left by an interrupted run has an unknown outcome: charge all of it.
            for request_id, amount in state.get("reservations", {}).items():
                if not _positive(float(amount)):
                    raise ValueError("ledger reservation is not a finite amount")
                self.charged_usd += float(amount)
                self.entries.append({"id": request_id, "charged_usd": float(amount), "outcome": "unknown_after_restart"})
            self._save()

    @property
    def outstanding_usd(self) -> float:
        return sum(self.reservations.values())

    def remaining_usd(self) -> float:
        with self._lock:
            return self.cap_usd - self.charged_usd - self.outstanding_usd

    def reserve(self, amount_usd: float, label: str) -> str:
        with self._lock:
            if self.halted:
                raise BudgetHalted(self.halted)
            if not _positive(amount_usd):
                raise BudgetHalted(f"reservation {amount_usd!r} is not a finite positive amount")
            if self.charged_usd + self.outstanding_usd + amount_usd > self.cap_usd + 1e-12:
                raise BudgetExhausted(
                    f"request not sent: charged {self.charged_usd:.4f} + in flight {self.outstanding_usd:.4f}"
                    f" + {amount_usd:.4f} > cap {self.cap_usd:.4f}")
            request_id = uuid.uuid4().hex
            self.reservations[request_id] = amount_usd
            self.entries.append({"id": request_id, "label": label, "reserved_usd": amount_usd})
            self._save()
            return request_id

    def settle(self, request_id: str, actual_usd: float | None, outcome: str) -> None:
        with self._lock:
            reserved = self.reservations.pop(request_id)
            if actual_usd is not None and not (isinstance(actual_usd, (int, float)) and math.isfinite(actual_usd)
                                               and actual_usd >= 0):
                actual_usd = None
            charged = reserved if actual_usd is None else actual_usd
            self.charged_usd += charged
            self.entries.append({"id": request_id, "charged_usd": charged, "outcome": outcome,
                                 "cost_known": actual_usd is not None})
            if actual_usd is not None and actual_usd > reserved + 1e-12:
                self.halted = f"request {request_id} cost {actual_usd:.6f} above its reservation {reserved:.6f}"
            self._save()
            self._lock.notify_all()

    def wait_idle(self, timeout_seconds: float) -> bool:
        """Wait for requests still in flight (e.g. siblings of a failed clip) to settle."""
        with self._lock:
            return self._lock.wait_for(lambda: not self.reservations, timeout=timeout_seconds)

    def _save(self) -> None:
        state = {"cap_usd": self.cap_usd, "charged_usd": self.charged_usd, "halted": self.halted,
                 "reservations": self.reservations, "entries": self.entries}
        _write_json(self.path, state)


class BudgetedTransport(httpx.BaseTransport):
    """Reserves before each request is sent and settles it from the response's usage."""

    def __init__(self, inner: httpx.BaseTransport, ledger: BudgetLedger, pricing: Pricing):
        self.inner, self.ledger, self.pricing = inner, ledger, pricing

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request_id = self.ledger.reserve(self.pricing.worst_case_usd, request.url.path)
        try:
            response = self.inner.handle_request(request)
            content = response.read()
        except BaseException:
            self.ledger.settle(request_id, None, "transport_error")
            raise
        actual = None
        if response.status_code == 200:
            try:
                actual = self.pricing.cost(json.loads(content).get("usageMetadata"))
            except (ValueError, AttributeError):
                actual = None
        self.ledger.settle(request_id, actual, f"http_{response.status_code}")
        # `read()` already undid Content-Encoding; passing that header on would make the client decode twice.
        headers = [(name, value) for name, value in response.headers.multi_items()
                   if name.lower() not in {"content-encoding", "content-length", "transfer-encoding"}]
        return httpx.Response(response.status_code, headers=headers, content=content, request=request)


# --- Scoring ----------------------------------------------------------------------------------------

_WORD = re.compile(r"[\w']+", re.UNICODE)


def tokens(text: str, language: str) -> list[str]:
    # Curly and straight apostrophes are the same to a listener: "weren’t" == "weren't".
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'").replace("‘", "'")
    if language == "zh":
        return [ch for ch in text if unicodedata.category(ch)[0] in {"L", "N"}]
    # A quote mark around a word ('tours', years') is punctuation, not a word or part of one.
    return [word for word in (raw.strip("'") for raw in _WORD.findall(text)) if word]


def timed_tokens(segments: list[dict], language: str) -> list[tuple[str, float]]:
    """Tokens with a time spread evenly across their segment."""
    out = []
    for segment in segments:
        words = tokens(segment["text"], language)
        start, end = float(segment["start"]), float(segment["end"])
        for index, word in enumerate(words):
            out.append((word, start + (end - start) * (index + 0.5) / len(words)))
    return out


def local_f1(hypothesis: list[tuple[str, float]], reference: list[tuple[str, float]],
             window: float = LOCAL_WINDOW_SECONDS) -> dict[str, float]:
    """Maximum one-to-one matching of equal tokens whose times differ by at most `window` seconds.

    Per token, both time lists are sorted; each hypothesis time takes the earliest reference time that
    is still within its window. For intervals of equal width this greedy is a maximum matching, so no
    valid pair is lost to a nearer but worse choice.
    """
    def by_word(items):
        grouped: dict[str, list[float]] = {}
        for word, at in items:
            grouped.setdefault(word, []).append(at)
        return {word: sorted(times) for word, times in grouped.items()}

    references = by_word(reference)
    matched = 0
    for word, times in by_word(hypothesis).items():
        candidates, next_ref = references.get(word, []), 0
        for at in times:
            while next_ref < len(candidates) and candidates[next_ref] < at - window:
                next_ref += 1
            if next_ref < len(candidates) and candidates[next_ref] <= at + window:
                matched += 1
                next_ref += 1
    precision = matched / len(hypothesis) if hypothesis else 0.0
    recall = matched / len(reference) if reference else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def word_error_rate(hypothesis: list[str], reference: list[str]) -> float:
    """Exact WER: Levenshtein distance over tokens (substitution, deletion, insertion cost 1) / reference length.

    Two rows of the dynamic program, so memory stays linear; time is len(reference) x len(hypothesis).
    """
    if not reference:
        return 0.0
    ids: dict[str, int] = {}
    ref = [ids.setdefault(word, len(ids)) for word in reference]
    hyp = [ids.setdefault(word, len(ids)) for word in hypothesis]
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i] + [0] * len(hyp)
        for j, hyp_word in enumerate(hyp, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ref_word != hyp_word))
        previous = current
    return previous[-1] / len(reference)


def score(segments: list[dict], reference: list[dict], language: str) -> dict[str, float]:
    hyp, ref = timed_tokens(segments, language), timed_tokens(reference, language)
    result = local_f1(hyp, ref)
    hyp_words, ref_words = [w for w, _ in hyp], [w for w, _ in ref]
    result["wer"] = word_error_rate(hyp_words, ref_words)
    bag = {}
    for word in hyp_words:
        bag[word] = bag.get(word, 0) + 1
    hits = 0
    for word in ref_words:
        if bag.get(word, 0) > 0:
            bag[word] -= 1
            hits += 1
    result["text_recall"] = hits / len(ref_words) if ref_words else 0.0
    return result


# --- Run --------------------------------------------------------------------------------------------


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def worst_case_usd(video: dict, pricing: Pricing, *, clip_seconds: int = 60, max_attempts: int = 2) -> float:
    clips = -(-int(video["duration_seconds"]) // clip_seconds)
    return clips * max_attempts * pricing.worst_case_usd


def run(videos: list[dict], references: Path, out: Path, ledger: BudgetLedger,
        transcribe: Callable[[dict], object], *, settle_timeout_seconds: float = 300.0,
        expected_failures: tuple[type[BaseException], ...] = (),
        clock: Callable[[], float] = time.monotonic) -> list[dict]:
    """Transcribe each video once, saving its result before the next; finished videos are not redone.

    A failure of an `expected_failures` type (the provider's own outcome) is a result and the next video
    runs. Any other exception is a fault of the harness or client: it is saved as `error` and the run stops,
    so a bug cannot keep spending on video after video. An `error` video is redone on the next run.
    """
    results = []
    for video in videos:
        path = out / f"{video['key']}.json"
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous["status"] in {"ok", "failed"}:
                results.append(previous)
                continue
        spent_before = ledger.charged_usd
        started = clock()
        record: dict = {"key": video["key"], "video_id": video["video_id"], "language": video["language"],
                        "duration_seconds": video["duration_seconds"]}
        stop = False
        try:
            transcription = transcribe(video)
            record["status"] = "ok"
            record["segments"] = [{"start": s.start, "end": s.end, "text": s.text} for s in transcription.segments]
            record["detected_language"] = transcription.language
            record["model_versions"] = list(getattr(transcription, "model_versions", ()))
            record["usage"] = transcription.usage
            reference = references / f"{video['key']}.json"
            if reference.exists():
                record["scores"] = score(record["segments"],
                                         json.loads(reference.read_text(encoding="utf-8"))["segments"], video["language"])
                record["scorer_version"] = SCORER_VERSION
        except BudgetExhausted as exc:
            record.update(status="budget_stopped", error=str(exc))
            stop = True
        except expected_failures as exc:  # the provider's outcome is a result; the next video still runs
            record.update(status="failed", error=describe_exception(exc), code=describe_exception(exc)["code"])
        except Exception as exc:
            record.update(status="error", error=describe_exception(exc))
            stop = True
        record["seconds"] = round(clock() - started, 1)
        # Siblings of a failed or stopped clip may still be in flight; their cost belongs to this video.
        record["settled"] = ledger.wait_idle(settle_timeout_seconds)
        record["charged_usd"] = round(ledger.charged_usd - spent_before, 6)
        _write_json(path, record)
        results.append(record)
        if stop or not record["settled"] or ledger.halted:
            break
    summary = {"charged_usd": ledger.charged_usd, "cap_usd": ledger.cap_usd, "halted": ledger.halted,
               "videos": [{k: v for k, v in r.items() if k != "segments"} for r in results]}
    _write_json(out / "summary.json", summary)
    return results


def rescore(out: Path, references: Path) -> list[dict]:
    """Score saved transcripts again with the current scorer and the given references; no request is sent.

    A result is rescored when its scorer version or its reference version differs from the current ones.
    Earlier scores are kept in `scores_history` with both versions (a result without them is scorer 1,
    reference 1), so a changed scorer or a corrected reference never silently replaces the figures a
    decision was based on.
    """
    changed = []
    for path in sorted(out.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("status") != "ok" or "segments" not in record:
            continue
        reference_path = references / f"{record['key']}.json"
        if not reference_path.exists():
            continue
        reference = json.loads(reference_path.read_text(encoding="utf-8"))
        reference_version = reference.get("reference_version", 1)
        scorer_version = record.get("scorer_version", 1)
        if (scorer_version, record.get("reference_version", 1)) == (SCORER_VERSION, reference_version):
            continue
        history = list(record.get("scores_history", []))
        if "scores" in record:
            history.append({"scorer_version": scorer_version, "reference_version": record.get("reference_version", 1),
                            "scores": record["scores"]})
        record.update(scores=score(record["segments"], reference["segments"], record["language"]),
                      scorer_version=SCORER_VERSION, reference_version=reference_version, scores_history=history)
        _write_json(path, record)
        changed.append(record)
    return changed


def correct_reference(reference: dict, labels: list[str], hypothesis: list[dict] | None = None,
                      language: str = "en", window_seconds: float = 10.0) -> tuple[dict, list[dict]]:
    """Remove verified non-speech labels (exact strings) from a reference; return it and a change table.

    Only the listed strings go: a speaker tag or a sound description that review confirmed is not spoken.
    Any other bracketed or parenthesized text stays, since it can be speech. When the saved model
    transcript is given, each change records whether the removed words were heard there near that time,
    which would argue that they were spoken after all.
    """
    changes, segments = [], []
    for index, segment in enumerate(reference["segments"]):
        text = segment["text"]
        removed = [label for label in labels if label in text]
        for label in removed:
            text = text.replace(label, " ")
        text = " ".join(text.split())
        if removed:
            change = {"segment": index, "start": segment["start"], "end": segment["end"],
                      "before": segment["text"], "after": text, "removed": removed}
            if hypothesis is not None:
                nearby = {word for part in hypothesis
                          if part["end"] >= segment["start"] - window_seconds
                          and part["start"] <= segment["end"] + window_seconds
                          for word in tokens(part["text"], language)}
                label_words = {word for label in removed for word in tokens(label, language)}
                change["label_words_heard_nearby"] = sorted(label_words & nearby)
            changes.append(change)
        segments.append({**segment, "text": text})
    corrected = {**reference, "segments": segments,
                 "reference_version": reference.get("reference_version", 1) + 1,
                 "corrected_from": reference.get("source"), "removed_labels": labels}
    return corrected, changes


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["rescore"]:
        rescorer = argparse.ArgumentParser(description="score saved results again; sends no request")
        rescorer.add_argument("--references", type=Path, required=True)
        rescorer.add_argument("--out", type=Path, required=True)
        args = rescorer.parse_args(argv[1:])
        for record in rescore(args.out, args.references):
            before = record["scores_history"][-1] if record["scores_history"] else {"scores": {}}
            print(record["key"], f"scorer {before.get('scorer_version')}->{record['scorer_version']}",
                  f"reference {before.get('reference_version')}->{record['reference_version']}",
                  {k: (round(before["scores"].get(k, float("nan")), 4), round(v, 4)) for k, v in record["scores"].items()})
        return 0
    if argv[:1] == ["correct-references"]:
        corrector = argparse.ArgumentParser(description="remove verified non-speech labels; sends no request")
        corrector.add_argument("--references", type=Path, required=True, help="original references (kept as they are)")
        corrector.add_argument("--labels", type=Path, required=True, help="JSON list of exact label strings")
        corrector.add_argument("--into", type=Path, required=True, help="directory for corrected references")
        corrector.add_argument("--transcripts", type=Path, help="saved results, to check the labels were not heard")
        args = corrector.parse_args(argv[1:])
        if args.into.resolve() == args.references.resolve():
            corrector.error("--into must differ from --references: originals are kept")
        labels = json.loads(args.labels.read_text(encoding="utf-8"))
        table = {}
        for path in sorted(args.references.glob("*.json")):
            reference = json.loads(path.read_text(encoding="utf-8"))
            result = args.transcripts / path.name if args.transcripts else None
            hypothesis = (json.loads(result.read_text(encoding="utf-8")).get("segments")
                          if result and result.exists() else None)
            corrected, changes = correct_reference(reference, labels, hypothesis)
            _write_json(args.into / path.name, corrected)
            table[path.stem] = changes
            print(path.stem, len(changes), "segments changed")
        _write_json(args.into / "changes.json", table)
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--videos", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cap-usd", type=float, required=True)
    parser.add_argument("--input-usd-per-million", type=float, required=True)
    parser.add_argument("--output-usd-per-million", type=float, required=True)
    parser.add_argument("--max-input-tokens", type=int, required=True)
    parser.add_argument("--max-output-tokens", type=int, required=True)
    parser.add_argument("--model", required=True, help="Gemini model code, e.g. gemini-3.6-flash")
    parser.add_argument("--execute", action="store_true", help="call Gemini (owner-approved runs only)")
    args = parser.parse_args(argv)

    if Path(args.out).resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("--out must be outside the repository")
    pricing = Pricing(args.input_usd_per_million, args.output_usd_per_million,
                      args.max_input_tokens, args.max_output_tokens)
    videos = json.loads(args.videos.read_text(encoding="utf-8"))
    for video in videos:
        print(f"{video['key']}: {video['duration_seconds']} s, worst case {worst_case_usd(video, pricing):.2f} USD")
    print(f"per-request reservation {pricing.worst_case_usd:.4f} USD; cap {args.cap_usd:.2f} USD")
    if not args.execute:
        print("dry run: no request sent")
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app.modules.content.application.ports import ContentProviderFailure, UnsupportedSourceContent
    from app.modules.content.infrastructure.gemini_transcription import GeminiYouTubeTranscriber
    from app.platform.config import settings

    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)
    transport = BudgetedTransport(httpx.HTTPTransport(), ledger, pricing)
    transcriber = GeminiYouTubeTranscriber(
        api_key=settings.GEMINI_API_KEY, model=args.model,
        catalog_languages=lambda: sorted({v["language"] for v in videos}),
        timeout_seconds=settings.AI_TRANSCRIPTION_TIMEOUT_SECONDS,
        deadline_seconds=settings.AI_TRANSCRIPTION_DEADLINE_SECONDS,
        thinking_level=settings.AI_TRANSCRIPTION_THINKING_LEVEL or None, transport=transport,
    )
    results = run(videos, args.references, args.out, ledger,
                  lambda video: transcriber.transcribe(video["video_id"], int(video["duration_seconds"])),
                  settle_timeout_seconds=settings.AI_TRANSCRIPTION_TIMEOUT_SECONDS + 30,
                  expected_failures=(ContentProviderFailure, UnsupportedSourceContent))
    print(json.dumps({"model": args.model, "charged_usd": round(ledger.charged_usd, 4), "halted": ledger.halted,
                      "videos": {r["key"]: r["status"] for r in results}}, indent=1))
    return 0 if all(r["status"] == "ok" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
