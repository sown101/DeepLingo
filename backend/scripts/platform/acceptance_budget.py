"""M1 acceptance budget: worst-case ceilings for one full EN run and one full ZH run, from official unit prices and the code's
own bounds. Offline arithmetic only: it reads no configuration, calls no provider and writes nothing.

Sources (checked 2026-10-24):
- Gemini: https://ai.google.dev/gemini-api/docs/pricing, gemini-3.5-flash-lite paid tier: $0.30 per 1M input (text, image,
  video and audio alike), $2.50 per 1M output.
- Azure Speech: https://azure.microsoft.com/en-us/pricing/details/speech/: Real-time Transcription $1 per audio hour;
  Pronunciation Assessment (prosody) $0.30 per hour per feature; Neural Text to Speech $15 per 1M characters.

Assumptions, each stated where it is used: the audio token rate for gemini-3.5-flash-lite is not published separately, so
the bound is 40 tokens per second (above the 25 tokens per second the same page gives for audio models); the Azure tier is
pay-as-you-go (the free allowances are not counted); prosody is enabled only for en-US, as in the code.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal

MILLION = Decimal(1_000_000)
HOUR_SECONDS = Decimal(3600)

# --- unit prices (USD) -----------------------------------------------------------------------------------------------
GEMINI_INPUT_PER_MILLION = Decimal("0.30")
GEMINI_OUTPUT_PER_MILLION = Decimal("2.50")
AZURE_STT_PER_HOUR = Decimal("1.00")
AZURE_PA_PROSODY_PER_HOUR = Decimal("0.30")
AZURE_TTS_PER_MILLION_CHARS = Decimal("15")

# --- bounds (code or plan) -------------------------------------------------------------------------------------------
AUDIO_TOKENS_PER_SECOND = 40  # assumption: conservative against the 25/s the price page gives for audio models
TEXT_INPUT_CAP_TOKENS = 8000  # plan: the request guard refuses a larger prompt before it is sent
TEXT_OUTPUT_CAP_TOKENS = 2000  # plan: the request guard refuses a request without a max_tokens at or below this
STT_OUTPUT_CAP_TOKENS = 500  # plan: a transcript of a 15-second turn is far shorter
COMPANION_TURN_MAX_SECONDS = 15  # app/modules/learning/api/speaking.py (COMPANION_TURN_MAX_MS)
SHADOWING_MAX_SECONDS = 60  # app/modules/learning/api/speaking.py (SHADOWING_MAX_MS)
TTS_MAX_CHARS = 600  # app/modules/learning/infrastructure/speech/azure_tts.py (MAX_TEXT_CHARS)
OPENING_TEXT_ATTEMPTS = 2  # handoff: one open = 2 text attempts
TURN_TEXT_ATTEMPTS = 3  # handoff: agent, plain and fallback text attempts for one learner turn
TURN_TTS_CALLS = 2  # handoff: at most 2 TTS per learner turn
TURN_PA_CALLS = 1  # handoff: all-tools adds one assessment call per learner turn

# --- the planned run: the counts a full run may use, enforced by the guard, not by this file -----------------------
PLANNED = {"region_text_requests": 4, "learner_turns": 2, "shadowing_attempts": 2}


def text_request_usd() -> Decimal:
    """One text request at the input and output caps."""
    return (TEXT_INPUT_CAP_TOKENS * GEMINI_INPUT_PER_MILLION + TEXT_OUTPUT_CAP_TOKENS * GEMINI_OUTPUT_PER_MILLION) / MILLION


def stt_request_usd(seconds: int = COMPANION_TURN_MAX_SECONDS) -> Decimal:
    """One speech-to-text request: the audio at the token bound, the transcript at its output cap."""
    audio_tokens = seconds * AUDIO_TOKENS_PER_SECOND
    return (audio_tokens * GEMINI_INPUT_PER_MILLION + STT_OUTPUT_CAP_TOKENS * GEMINI_OUTPUT_PER_MILLION) / MILLION


def tts_call_usd() -> Decimal:
    """One synthesis call at the character bound."""
    return TTS_MAX_CHARS * AZURE_TTS_PER_MILLION_CHARS / MILLION


def pa_call_usd(seconds: int, *, prosody: bool) -> Decimal:
    """One pronunciation assessment: real-time transcription billed per audio second, plus prosody where enabled."""
    per_hour = AZURE_STT_PER_HOUR + (AZURE_PA_PROSODY_PER_HOUR if prosody else Decimal(0))
    return Decimal(seconds) * per_hour / HOUR_SECONDS


def turn_usd(*, prosody: bool) -> Decimal:
    """One learner companion turn with every tool: STT, the text attempts, TTS and one assessment, at their bounds."""
    return (stt_request_usd() + TURN_TEXT_ATTEMPTS * text_request_usd() + TURN_TTS_CALLS * tts_call_usd()
            + TURN_PA_CALLS * pa_call_usd(COMPANION_TURN_MAX_SECONDS, prosody=prosody))


def run_plan(language: str) -> dict:
    """The worst case of one full run in one language, by path, with the request and duration counts it implies."""
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    prosody = language == "en"  # the code enables prosody for en-US only
    region = PLANNED["region_text_requests"] * text_request_usd()
    opening = OPENING_TEXT_ATTEMPTS * text_request_usd()
    turns = PLANNED["learner_turns"] * turn_usd(prosody=prosody)
    shadowing = PLANNED["shadowing_attempts"] * pa_call_usd(SHADOWING_MAX_SECONDS, prosody=prosody)
    total = region + opening + turns + shadowing
    return {
        "language": language, "prosody": prosody,
        "by_path_usd": {"region_preparation": region, "companion_opening": opening,
                        "companion_turns": turns, "shadowing_assessment": shadowing},
        "counts": {
            "text_requests": PLANNED["region_text_requests"] + OPENING_TEXT_ATTEMPTS
                             + PLANNED["learner_turns"] * TURN_TEXT_ATTEMPTS,
            "stt_requests": PLANNED["learner_turns"],
            "tts_calls": PLANNED["learner_turns"] * TURN_TTS_CALLS,
            "assessment_calls": PLANNED["learner_turns"] * TURN_PA_CALLS + PLANNED["shadowing_attempts"],
            "assessment_seconds": PLANNED["learner_turns"] * COMPANION_TURN_MAX_SECONDS
                                  + PLANNED["shadowing_attempts"] * SHADOWING_MAX_SECONDS,
            "tts_chars_max": PLANNED["learner_turns"] * TURN_TTS_CALLS * TTS_MAX_CHARS,
        },
        "worst_case_usd": total,
        "proposed_run_cap_usd": ceiling_cap(total),
    }


def ceiling_cap(total: Decimal) -> Decimal:
    """The run cap: the worst case with 50% headroom for what the plan does not count (retries of a refused turn, a
    second opening), rounded up to the cent. Headroom is reserved money, not spent money."""
    return (total * Decimal("1.5")).quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def unit_facts() -> dict[str, str]:
    """The per-call worst cases, as text for the report."""
    return {
        "text_request_usd": f"{text_request_usd():.7f}",
        "stt_request_usd": f"{stt_request_usd():.7f}",
        "tts_call_usd": f"{tts_call_usd():.7f}",
        "pa_shadowing_usd_en": f"{pa_call_usd(SHADOWING_MAX_SECONDS, prosody=True):.7f}",
        "pa_shadowing_usd_zh": f"{pa_call_usd(SHADOWING_MAX_SECONDS, prosody=False):.7f}",
    }


def main() -> None:
    import json

    report = {"unit": unit_facts(), "en": run_plan("en"), "zh": run_plan("zh")}

    def plain(value):
        if isinstance(value, Decimal):
            return f"{value:.7f}"
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items()}
        return value

    print(json.dumps(plain(report), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
