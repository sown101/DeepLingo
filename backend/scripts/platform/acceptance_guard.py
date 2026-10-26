"""Admission guard of an acceptance run, as a pure function: it decides before a request is sent, and returns the reservation
the request must hold. Offline: no provider, no ledger, no configuration.

It refuses rather than clamps. A request without a usable max_tokens, or with one above the output bound, is refused: the
production reservation clamps the output to the price table's maximum but sends the request's own max_tokens, so a clamp
would hold less than the request can cost. A prompt whose byte size, plus the audio's token bound, exceeds the input bound
is refused for the same reason. Every reservation is the one the bounds prove; nothing here estimates from the payload
past what is measured.
"""
from __future__ import annotations

import math
from decimal import Decimal

from scripts.platform import acceptance_budget as budget

OUTPUT_BOUND_TOKENS = budget.OUTPUT_BOUND_TOKENS
STT_MAX_SECONDS = budget.COMPANION_TURN_MAX_SECONDS  # the API's own bound for a learner turn
PA_MAX_SECONDS = budget.SHADOWING_MAX_SECONDS  # the API's own bound for shadowing
TTS_MAX_TEXT_CHARS = 600  # app/modules/learning/infrastructure/speech/azure_tts.py (MAX_TEXT_CHARS)


class Refused(ValueError):
    """The request is refused before anything is sent."""


def _max_tokens_ok(max_tokens: object) -> bool:
    return isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and 1 <= max_tokens <= OUTPUT_BOUND_TOKENS


def admit_text(*, text_bytes: int, max_tokens: object) -> Decimal:
    """A text request (companion turn, region question set). text_bytes is the wire size of the body: tokens are never
    more than bytes, so this bound is sound without a tokenizer."""
    if not _max_tokens_ok(max_tokens):
        raise Refused("max_tokens is missing or above the output bound")
    if text_bytes > budget.INPUT_BOUND_TOKENS:
        raise Refused("prompt above the input bound")
    return budget.text_request_usd(int(max_tokens))


def admit_stt(*, text_bytes: int, audio_bytes_pcm: int, sample_rate: int, max_tokens: object) -> Decimal:
    """A speech-to-text request. The audio is bounded by its duration, measured from the PCM the request carries, and
    counted at the audio token rate; the text part is counted by its bytes."""
    if not _max_tokens_ok(max_tokens):
        raise Refused("max_tokens is missing or above the output bound")
    seconds = audio_bytes_pcm / (2 * sample_rate)
    if seconds > STT_MAX_SECONDS:
        raise Refused("audio longer than the learner-turn bound")
    audio_tokens = math.ceil(seconds * budget.AUDIO_TOKENS_PER_SECOND)
    if text_bytes + audio_tokens > budget.INPUT_BOUND_TOKENS:
        raise Refused("prompt and audio above the input bound")
    return budget.text_request_usd(int(max_tokens))


def admit_tts(*, text_chars: int, ssml_chars: int) -> Decimal:
    """A synthesis call. The text is refused above the client's bound; the reservation is for the whole SSML, the
    conservative billed size until the Azure unit is confirmed."""
    if text_chars > TTS_MAX_TEXT_CHARS:
        raise Refused("text above the synthesis bound")
    if ssml_chars > budget.TTS_BILLED_CHARS:
        raise Refused("SSML above the reserved billed size")
    return budget.ceil8(Decimal(ssml_chars) * budget.AZURE_TTS_PER_MILLION_CHARS / budget.MILLION)


def admit_pa(*, pcm_bytes: int, sample_rate: int, language: str) -> Decimal:
    """A pronunciation assessment. Reserved for the exact audio duration (rounded up to the millisecond): the billed unit
    is the audio second, so the duration is the cost itself, not an estimate."""
    seconds = pcm_bytes / (2 * sample_rate)
    if seconds > PA_MAX_SECONDS:
        raise Refused("audio longer than the shadowing bound")
    milliseconds = math.ceil(seconds * 1000)
    rate = budget.AZURE_STT_PER_HOUR + (budget.AZURE_PA_PROSODY_PER_HOUR if language == "en" else Decimal(0))
    return budget.ceil8(Decimal(milliseconds) * rate / Decimal(3600 * 1000))
