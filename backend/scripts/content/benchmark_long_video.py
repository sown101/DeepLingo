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
import difflib
import json
import os
import re
import sys
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

LOCAL_WINDOW_SECONDS = 3.0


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
        if min(self.input_usd_per_million, self.output_usd_per_million) <= 0 \
                or min(self.max_input_tokens, self.max_output_tokens) <= 0:
            raise ValueError("prices and per-request token bounds must be positive")

    @property
    def worst_case_usd(self) -> float:
        return (self.max_input_tokens * self.input_usd_per_million
                + self.max_output_tokens * self.output_usd_per_million) / 1_000_000

    def cost(self, usage: object) -> float | None:
        """Actual cost of one response, or None when its usage cannot be read (never zero by default)."""
        if not isinstance(usage, dict):
            return None
        try:
            prompt = int(usage["promptTokenCount"])
            output = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        except (KeyError, TypeError, ValueError):
            return None
        if prompt < 0 or output < 0:
            return None
        return (prompt * self.input_usd_per_million + output * self.output_usd_per_million) / 1_000_000


class BudgetLedger:
    """Persisted, thread-safe spend: charged amounts plus reservations of requests in flight."""

    def __init__(self, path: Path, cap_usd: float):
        if cap_usd <= 0:
            raise ValueError("cap must be positive")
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
            self.halted = state.get("halted")
            self.entries = list(state.get("entries", []))
            # A reservation left by an interrupted run has an unknown outcome: charge all of it.
            for request_id, amount in state.get("reservations", {}).items():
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
        return httpx.Response(response.status_code, headers=response.headers, content=content, request=request)


# --- Scoring ----------------------------------------------------------------------------------------

_WORD = re.compile(r"[\w']+", re.UNICODE)


def tokens(text: str, language: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    if language == "zh":
        return [ch for ch in text if unicodedata.category(ch)[0] in {"L", "N"}]
    return _WORD.findall(text)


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
    """One-to-one matches of equal tokens whose times differ by at most `window` seconds."""
    by_word: dict[str, list[float]] = {}
    for word, at in reference:
        by_word.setdefault(word, []).append(at)
    used: dict[str, set[int]] = {}
    matched = 0
    for word, at in hypothesis:
        candidates = by_word.get(word, [])
        taken = used.setdefault(word, set())
        best = min((i for i, ref_at in enumerate(candidates) if i not in taken and abs(ref_at - at) <= window),
                   key=lambda i: abs(candidates[i] - at), default=None)
        if best is not None:
            taken.add(best)
            matched += 1
    precision = matched / len(hypothesis) if hypothesis else 0.0
    recall = matched / len(reference) if reference else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def word_error_rate(hypothesis: list[str], reference: list[str]) -> float:
    """Approximate WER from a difflib alignment (substitutions, deletions, insertions over reference length)."""
    errors = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, reference, hypothesis, autojunk=False).get_opcodes():
        if op != "equal":
            errors += max(i2 - i1, j2 - j1)
    return errors / len(reference) if reference else 0.0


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
        clock: Callable[[], float] = time.monotonic) -> list[dict]:
    """Transcribe each video once, saving its result before the next; finished videos are not redone."""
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
            record["usage"] = transcription.usage
            reference = references / f"{video['key']}.json"
            if reference.exists():
                record["scores"] = score(record["segments"],
                                         json.loads(reference.read_text(encoding="utf-8"))["segments"], video["language"])
        except BudgetExhausted as exc:
            record.update(status="budget_stopped", error=str(exc))
            stop = True
        except Exception as exc:  # a failed video is a result; the next one still runs
            record.update(status="failed", error=type(exc).__name__, code=getattr(exc, "code", None))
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--videos", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cap-usd", type=float, required=True)
    parser.add_argument("--input-usd-per-million", type=float, required=True)
    parser.add_argument("--output-usd-per-million", type=float, required=True)
    parser.add_argument("--max-input-tokens", type=int, required=True)
    parser.add_argument("--max-output-tokens", type=int, required=True)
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
    from app.modules.content.infrastructure.gemini_transcription import GeminiYouTubeTranscriber
    from app.platform.config import settings

    ledger = BudgetLedger(args.out / "ledger.json", args.cap_usd)
    transport = BudgetedTransport(httpx.HTTPTransport(), ledger, pricing)
    transcriber = GeminiYouTubeTranscriber(
        api_key=settings.GEMINI_API_KEY, model=settings.AI_TRANSCRIPTION_MODEL,
        catalog_languages=lambda: sorted({v["language"] for v in videos}),
        timeout_seconds=settings.AI_TRANSCRIPTION_TIMEOUT_SECONDS,
        deadline_seconds=settings.AI_TRANSCRIPTION_DEADLINE_SECONDS,
        thinking_level=settings.AI_TRANSCRIPTION_THINKING_LEVEL or None, transport=transport,
    )
    results = run(videos, args.references, args.out, ledger,
                  lambda video: transcriber.transcribe(video["video_id"], int(video["duration_seconds"])),
                  settle_timeout_seconds=settings.AI_TRANSCRIPTION_TIMEOUT_SECONDS + 30)
    print(json.dumps({"charged_usd": round(ledger.charged_usd, 4), "halted": ledger.halted,
                      "videos": {r["key"]: r["status"] for r in results}}, indent=1))
    return 0 if all(r["status"] == "ok" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
