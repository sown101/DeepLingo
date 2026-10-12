"""ADR-018 phase-1 qualification on the development project: real model, transcription and TTS.

Learner turns are synthetic: Azure TTS speaks scripted beginner answers (including mistakes)
as 16 kHz WAV, which go through the same service path as a client upload. Nothing is
written to the database; the service only reads the learner's Library and review data.

    venv/Scripts/python.exe -m scripts.learning.qualify_companion --user <uuid> \
        --entry video --library-item <uuid> --language en --turns "I like fly." "Yes, airport is big."

Prints, per turn: transcript, reply, Vietnamese line, hints, correction, used items, audio
status and latency; plus contract failures. Bodies are printed only here, never logged.
"""
import argparse
import sys
import time
from types import SimpleNamespace
from uuid import UUID

import httpx

from app.bootstrap.wiring.speaking import get_companion_service
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import CompanionEntry
from app.modules.learning.domain.speech_audio import parse_wav
from app.modules.learning.infrastructure.speech.azure_tts import DEFAULT_VOICES
from app.platform.config import settings


def learner_audio(text: str, language: str):
    locale, voice = DEFAULT_VOICES[language]
    ssml = f"<speak version='1.0' xml:lang='{locale}'><voice name='{voice}'>{text}</voice></speak>"
    response = httpx.post(
        f"https://{settings.AZURE_SPEECH_REGION}.tts.speech.microsoft.com/cognitiveservices/v1",
        content=ssml.encode("utf-8"), timeout=20,
        headers={"Ocp-Apim-Subscription-Key": settings.AZURE_SPEECH_KEY, "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "riff-16khz-16bit-mono-pcm", "User-Agent": "deeplingo-qualification"},
    )
    response.raise_for_status()
    return parse_wav(response.content, max_duration_ms=15_000)


def show(label, view, seconds):
    print(f"\n== {label} ({seconds:.1f}s) turn={view.turn} next={view.next} finished={view.finished} "
          f"audio={view.audio_status}")
    if view.learner_transcript is not None:
        print(f"  learner said : {view.learner_transcript}")
    print(f"  companion    : {view.reply}")
    print(f"  vi           : {view.reply_support}")
    hints = view.hints
    print(f"  hint 1       : {hints.question}")
    print(f"  hint 2       : {[item.text for item in hints.items]}")
    print(f"  hint 3       : {hints.frame.frame + ' | ' + hints.frame.reason if hints.frame else None}")
    print(f"  hint 4       : {hints.model_sentence}")
    if view.correction:
        print(f"  correction   : '{view.correction.quote}' -> '{view.correction.suggestion}' | {view.correction.note}")
    print(f"  used items   : {[item.text for item in view.used_items]}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True, type=UUID)
    parser.add_argument("--entry", required=True, choices=[entry.value for entry in CompanionEntry])
    parser.add_argument("--library-item", type=UUID)
    parser.add_argument("--language", required=True, help="learning language for this run (profile not changed)")
    parser.add_argument("--turns", nargs="+", required=True, help="scripted learner answers")
    args = parser.parse_args()
    if settings.ENVIRONMENT == "production":
        print("refused: qualification runs on development only")
        return 2

    service = get_companion_service()
    profile = SimpleNamespace(language_code=args.language, support_language_code="vi")
    service.preferences = SimpleNamespace(get_profile_for_user=lambda user_id: profile)
    user = CurrentUser(id=args.user)

    started = time.perf_counter()
    view = service.start(user, CompanionEntry(args.entry), args.library_item)
    show("start", view, time.perf_counter() - started)
    for index, text in enumerate(args.turns, start=1):
        if view.session_ticket is None:
            break
        audio = learner_audio(text, args.language)
        started = time.perf_counter()
        try:
            view = service.turn(user, view.session_ticket, audio)
        except SpeakingPracticeError as exc:
            print(f"\n== turn {index} FAILED {exc.kind}/{exc.code}")
            continue
        show(f"turn {index} (scripted: {text})", view, time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
