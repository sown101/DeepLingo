"""ADR-021 G0 companion eval and baseline on the development project.

Plays scripted A1 / HSK1 learners (scripts/learning/companion_eval/scenarios.py) through the real
service path with the configured model, then reports deterministic check findings, latency per
phase (p50/p95) and tokens per session. Nothing is written to the database: memory is replaced by
a discarding stand-in, and the service only reads the learner's Library and review data.

    venv/Scripts/python.exe -m scripts.learning.eval_companion --user <uuid> \
        --video-en <library-item-uuid> --video-zh <library-item-uuid> [--language en] \
        [--scenario en-mistakes ...] [--with-audio] [--no-tts] [--price-in 0.1 --price-out 0.4]

By default learner lines are injected as text (isolates the model; no speech cost). --with-audio speaks
them with Azure TTS and transcribes them for the full-path latency. Prints bodies and saves them to
.qualification_runs/ (git-ignored, local only); nothing here is logged by the service.
Exit code 1 when a hard finding appears.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from app.bootstrap.wiring.speaking import get_companion_service
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.domain.companion import CompanionEntry
from app.platform.config import settings
from scripts.learning.companion_eval.runner import (
    Capture,
    DiscardMemory,
    ScriptedTranscriber,
    run_scenario,
    summarize,
)
from scripts.learning.companion_eval.scenarios import select

RUNS_DIR = Path(".qualification_runs")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True, type=UUID)
    parser.add_argument("--entry", default="video", choices=[entry.value for entry in CompanionEntry])
    parser.add_argument("--video-en", type=UUID, help="Library item of a ready English video (entry video)")
    parser.add_argument("--video-zh", type=UUID, help="Library item of a ready Chinese video (entry video)")
    parser.add_argument("--language", choices=["en", "zh"])
    parser.add_argument("--scenario", nargs="*", default=[])
    parser.add_argument("--with-audio", action="store_true", help="speak and transcribe the learner lines")
    parser.add_argument("--no-tts", action="store_true", help="skip reply synthesis")
    parser.add_argument("--tools", action="store_true", help="ADR-021 G2: allow one dictionary lookup per turn")
    parser.add_argument("--price-in", type=float, help="USD per 1M input tokens, for a cost estimate")
    parser.add_argument("--price-out", type=float, help="USD per 1M output tokens, for a cost estimate")
    args = parser.parse_args()
    if settings.ENVIRONMENT == "production":
        print("refused: the eval runs on development only")
        return 2

    entry = CompanionEntry(args.entry)
    items = {"en": args.video_en, "zh": args.video_zh}
    scenarios = select(args.language, tuple(args.scenario))
    if entry == CompanionEntry.VIDEO and any(items[s.language] is None for s in scenarios):
        print("entry video needs --video-en / --video-zh for every language selected")
        return 2

    service = get_companion_service()
    service.memory = DiscardMemory()
    if args.no_tts:
        service.synthesizer = None
    if args.tools:
        from app.bootstrap.wiring.content import get_word_concept_service
        from app.bootstrap.wiring.speaking import _DictionaryLookup
        service.word_lookup = _DictionaryLookup(get_word_concept_service())
    audio_for = None
    if args.with_audio:
        from scripts.learning.qualify_companion import learner_audio
        audio_for = learner_audio
    else:
        service.transcriber = ScriptedTranscriber()
    user = CurrentUser(id=args.user)

    results = []
    with Capture() as capture:
        for scenario in scenarios:
            profile = SimpleNamespace(language_code=scenario.language, support_language_code="vi")
            service.preferences = SimpleNamespace(get_profile_for_user=lambda user_id, profile=profile: profile)
            started = time.perf_counter()
            result = run_scenario(service, user, scenario, entry=entry, library_item_id=items[scenario.language],
                                  capture=capture, audio_for=audio_for)
            results.append(result)
            print(f"\n=== {scenario.id}: {scenario.purpose} ({time.perf_counter() - started:.1f}s)")
            for call in result.calls:
                trace = call.trace or {}
                print(f"  [{call.label}] {call.wall_ms} ms model={trace.get('model_ms')} "
                      f"attempts={trace.get('model_attempts')} {call.error or ''}")
                if call.learner_text:
                    print(f"      learner : {call.learner_text}")
                if call.reply:
                    print(f"      reply   : {call.reply}\n      vi      : {call.reply_support}")
                if call.correction:
                    print(f"      correct : {call.correction} (next={call.next})")
                for word in call.looked_up:
                    print(f"      lookup  : {word}")
            for finding in result.findings:
                print(f"  {'HARD' if finding.hard else 'soft'} {finding.check} turn={finding.turn}: {finding.detail}")

    summary = summarize(results)
    summary["mode"] = "full path (real speech and transcription)" if args.with_audio else (
        "text lines (transcribe_ms is a stand-in, not a measurement)")
    if args.price_in is not None and args.price_out is not None and summary["sessions"]:
        per = summary["tokens_per_session"]
        summary["estimated_usd_per_session"] = round(
            (per["prompt"] * args.price_in + (per["completion"] + per["reasoning"]) * args.price_out) / 1_000_000, 5)
    print("\n=== summary")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / f"companion_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({
        "environment": settings.ENVIRONMENT, "model": getattr(service.model, "model_name", None),
        "entry": entry.value, "with_audio": args.with_audio, "tools": args.tools, "summary": summary,
        "scenarios": [{
            "id": r.scenario.id, "purpose": r.scenario.purpose,
            "findings": [vars(f) for f in r.findings],
            "calls": [{k: v for k, v in vars(c).items()} for c in r.calls],
        } for r in results],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nsaved {out}")
    return 1 if summary["hard_findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
