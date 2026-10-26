"""M1 acceptance budget: worst-case reservations for one full EN run and one full ZH run, from official unit prices, the
code's own bounds, and the payloads measured by acceptance_payloads.py. Offline arithmetic only: it reads no configuration,
calls no provider and writes nothing.

Sources (checked 2026-10-24):
- Gemini: https://ai.google.dev/gemini-api/docs/pricing, gemini-3.5-flash-lite paid tier: $0.30 per 1M input (text, image,
  video and audio alike), $2.50 per 1M output.
- Azure Speech: https://azure.microsoft.com/en-us/pricing/details/speech/: Real-time Transcription $1 per audio hour;
  Pronunciation Assessment (prosody) $0.30 per hour per feature; Neural Text to Speech $15 per 1M characters.

Proven by measurement (acceptance_payloads.py, real builders, synthetic data): the wire size of every request in the plan,
and the SSML size of a 600-character synthesis (716 characters EN, 720 ZH).
Assumed, not proven: the audio token rate (40 tokens per second, conservative against the 25 the page gives for audio models);
that thinking tokens count within max_tokens; the Azure billing unit (SSML characters, the whole SSML, conservative); the
Pronunciation Assessment billing unit (audio seconds at real-time transcription, plus prosody for en-US); pay-as-you-go tier.
"""
from __future__ import annotations

import math
from decimal import ROUND_CEILING, Decimal

MILLION = Decimal(1_000_000)
HOUR_SECONDS = Decimal(3600)

# --- unit prices (USD) -----------------------------------------------------------------------------------------------
GEMINI_INPUT_PER_MILLION = Decimal("0.30")
GEMINI_OUTPUT_PER_MILLION = Decimal("2.50")
AZURE_STT_PER_HOUR = Decimal("1.00")
AZURE_PA_PROSODY_PER_HOUR = Decimal("0.30")
AZURE_TTS_PER_MILLION_CHARS = Decimal("15")

# --- bounds ---------------------------------------------------------------------------------------------------------
# The guard's input bound. Measured: the largest plan-size request is 10 921 bytes (companion, ZH, 5 messages of 300
# characters); tokens are never more than bytes, so 16 000 covers it with about 35% margin. Byte size is the guard's
# measure, not a token count.
INPUT_BOUND_TOKENS = 16000
OUTPUT_BOUND_TOKENS = 2000  # the acceptance table max_output_tokens; every measured path asks for less
COMPANION_OUTPUT_TOKENS = 1500  # measured: app/modules/learning/application/companion.py (max_tokens=1500)
STT_OUTPUT_TOKENS = 1500  # measured: speech_transcription.py (max_tokens=1500)
REGION_OUTPUT_TOKENS = 1600  # measured: region provider (max_tokens=1600)
AUDIO_TOKENS_PER_SECOND = 40  # assumption, see the module docstring
TTS_BILLED_CHARS = 720  # measured: the largest SSML for a 600-character text (ZH 720, EN 716)
COMPANION_TURN_MAX_SECONDS = 15  # app/modules/learning/api/speaking.py (COMPANION_TURN_MAX_MS)
SHADOWING_MAX_SECONDS = 60  # app/modules/learning/api/speaking.py (SHADOWING_MAX_MS)
OPENING_TEXT_ATTEMPTS = 2  # companion.py MODEL_ATTEMPTS = 2 per phase
TURN_TEXT_ATTEMPTS = 3  # handoff: agent, plain and fallback text attempts for one learner turn
TURN_TTS_CALLS = 2  # handoff: at most 2 TTS per learner turn
TURN_PA_CALLS = 1  # handoff: all-tools adds one assessment call per learner turn

# --- the planned run: counts the guard enforces, not this file -------------------------------------------------------
PLANNED = {"region_text_requests": 4, "learner_turns": 2, "shadowing_attempts": 2}


def ceil8(value: Decimal) -> Decimal:
    """Round up to the ledger's 1e-8 unit. The ledger stores numeric(14,8), which rounds to nearest; a reservation must
    not fall below the cost it protects, so it is rounded up before it is sent."""
    return value.quantize(Decimal("0.00000001"), rounding=ROUND_CEILING)


def text_request_usd(output_tokens: int) -> Decimal:
    """One text request at the input bound and the output the call asks for."""
    return ceil8((INPUT_BOUND_TOKENS * GEMINI_INPUT_PER_MILLION + output_tokens * GEMINI_OUTPUT_PER_MILLION) / MILLION)


def stt_request_usd() -> Decimal:
    """One speech-to-text request. The audio is bounded by its duration and is inside the input bound; the transcript is
    bounded by the call's max_tokens."""
    audio_tokens = COMPANION_TURN_MAX_SECONDS * AUDIO_TOKENS_PER_SECOND
    if audio_tokens >= INPUT_BOUND_TOKENS:
        raise ValueError("audio does not fit the input bound")
    return text_request_usd(STT_OUTPUT_TOKENS)


def tts_call_usd() -> Decimal:
    return ceil8(TTS_BILLED_CHARS * AZURE_TTS_PER_MILLION_CHARS / MILLION)


def pa_call_usd(seconds: int, *, prosody: bool) -> Decimal:
    """One assessment: real-time transcription per audio second, plus prosody where it is enabled."""
    per_hour = AZURE_STT_PER_HOUR + (AZURE_PA_PROSODY_PER_HOUR if prosody else Decimal(0))
    return ceil8(Decimal(seconds) * per_hour / HOUR_SECONDS)


def turn_usd(*, prosody: bool) -> dict[str, Decimal]:
    """One learner companion turn with every tool, by path: STT, the text attempts, TTS and one assessment."""
    return {
        "stt": stt_request_usd(),
        "text": TURN_TEXT_ATTEMPTS * text_request_usd(COMPANION_OUTPUT_TOKENS),
        "tts": TURN_TTS_CALLS * tts_call_usd(),
        "assessment": TURN_PA_CALLS * pa_call_usd(COMPANION_TURN_MAX_SECONDS, prosody=prosody),
    }


def run_plan(language: str) -> dict:
    """The worst case of one full run in one language, by path, with the requests and seconds it implies."""
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    prosody = language == "en"  # the code enables prosody for en-US only
    turn = turn_usd(prosody=prosody)
    region = PLANNED["region_text_requests"] * text_request_usd(REGION_OUTPUT_TOKENS)
    opening = OPENING_TEXT_ATTEMPTS * text_request_usd(COMPANION_OUTPUT_TOKENS)
    turns = PLANNED["learner_turns"] * sum(turn.values())
    shadowing = PLANNED["shadowing_attempts"] * pa_call_usd(SHADOWING_MAX_SECONDS, prosody=prosody)
    total = region + opening + turns + shadowing
    return {
        "language": language, "prosody": prosody,
        "by_path_usd": {"region_preparation": region, "companion_opening": opening, "companion_turns": turns,
                        "shadowing_assessment": shadowing},
        "per_turn_usd": {k: v for k, v in turn.items()},
        "counts": {
            "text_requests": PLANNED["region_text_requests"] + OPENING_TEXT_ATTEMPTS
                             + PLANNED["learner_turns"] * TURN_TEXT_ATTEMPTS,
            "stt_requests": PLANNED["learner_turns"],
            "tts_calls": PLANNED["learner_turns"] * TURN_TTS_CALLS,
            "assessment_calls": PLANNED["learner_turns"] * TURN_PA_CALLS + PLANNED["shadowing_attempts"],
            "assessment_seconds": PLANNED["learner_turns"] * COMPANION_TURN_MAX_SECONDS
                                  + PLANNED["shadowing_attempts"] * SHADOWING_MAX_SECONDS,
            "tts_billed_chars_max": PLANNED["learner_turns"] * TURN_TTS_CALLS * TTS_BILLED_CHARS,
        },
        "worst_case_usd": total,
        "proposed_run_cap_usd": ceiling_cap(total),
    }


def ceiling_cap(total: Decimal) -> Decimal:
    """The run cap: the worst case with 50% headroom for what the plan does not count, rounded up to the cent. The headroom
    is reserved money, not spent money; the scope cap refuses before it is exceeded."""
    return (total * Decimal("1.5")).quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def unit_facts() -> dict[str, str]:
    return {
        "text_request_companion_usd": f"{text_request_usd(COMPANION_OUTPUT_TOKENS)}",
        "text_request_region_usd": f"{text_request_usd(REGION_OUTPUT_TOKENS)}",
        "stt_request_usd": f"{stt_request_usd()}",
        "tts_call_usd": f"{tts_call_usd()}",
        "pa_turn_usd_en": f"{pa_call_usd(COMPANION_TURN_MAX_SECONDS, prosody=True)}",
        "pa_shadowing_usd_en": f"{pa_call_usd(SHADOWING_MAX_SECONDS, prosody=True)}",
        "pa_shadowing_usd_zh": f"{pa_call_usd(SHADOWING_MAX_SECONDS, prosody=False)}",
    }


def main() -> None:
    import json

    def plain(value):
        if isinstance(value, Decimal):
            return f"{value}"
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items()}
        return value

    report = {"unit": unit_facts(), "en": run_plan("en"), "zh": run_plan("zh")}
    print(json.dumps(plain(report), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
