"""M1 acceptance run: its configuration, its admission guard for text and speech-to-text, and its evidence journal.

Design: docs/review/m1-acceptance-run-design-v2-20261024.md. Everything here is switched on only by configuration of an
isolated acceptance runtime (ACCEPTANCE_RUN_ID with ACCEPTANCE_ISOLATED=1). When it is off, nothing in this module changes
the behaviour of the product.

One scope holds the whole run: kind `acceptance_run`, key = the run's UUID, cap = ACCEPTANCE_CAP_USD. Every request of the run
reserves against that scope in the ledger before it is sent, so the sum of reservations is bounded by the cap across every
process, not per process.

The guard refuses rather than clamps. It never returns a reservation below the cost the request can carry: the text bound
is the wire size of the body (a token is at least one byte, so the bound is sound without a tokenizer), and the audio bound
is the duration measured from the audio the request carries.
"""
from __future__ import annotations

import base64
import json
import math
import os
import struct
import threading
import uuid
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

from app.platform.llm.cost_context import ScopeBudget, set_acceptance_scope
from app.platform.llm.cost_ledger import AIBudgetMisconfigured

KIND = "acceptance_run"
AZURE_PROVIDER = "azure"
AZURE_PRICE_VERSION = "azure-speech-2026-10-24"
AZURE_TTS_MODEL = "tts-neural"
AZURE_PA_MODEL = "pronunciation-assessment"

# Bounds. The acceptance price table must carry these numbers for its model (checked by the settings validator).
INPUT_BOUND_TOKENS = 16000
OUTPUT_BOUND_TOKENS = 2000
AUDIO_TOKENS_PER_SECOND = 40
STT_MAX_SECONDS = 15  # the API's bound for a learner turn (COMPANION_TURN_MAX_MS)
PA_MAX_SECONDS = 60  # the API's bound for shadowing (SHADOWING_MAX_MS)
TTS_MAX_TEXT_CHARS = 600  # azure_tts.py MAX_TEXT_CHARS
TTS_BILLED_CHARS = 720  # measured: the largest SSML for a 600-character text
WAV_HEADER_BYTES = 44  # SpeechAudio.to_wav writes a canonical 44-byte header
PCM_SAMPLE_RATE = 16000
PCM_BYTES_PER_SECOND = 2 * PCM_SAMPLE_RATE

AZURE_TTS_PER_MILLION_CHARS = Decimal("15")
AZURE_STT_PER_HOUR = Decimal("1.00")
AZURE_PA_PROSODY_PER_HOUR = Decimal("0.30")

_LOCK = threading.Lock()
_CELERY_BASE: dict[str, Any] | None = None  # the Celery settings this process had before the run switched them


def queue_name(run_id: str) -> str:
    """The one queue the acceptance runtime publishes to and consumes from. Work of other deployments is never on it."""
    return f"acceptance-{run_id}"


class AcceptanceRefused(AIBudgetMisconfigured):
    """A request of the acceptance run that the guard refuses before anything is sent. It is a configuration refusal:
    the scope stops the run."""


def max_tokens_ok(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= OUTPUT_BOUND_TOKENS


def ceil8(value: Decimal) -> Decimal:
    """Round up to the ledger's 1e-8 unit (numeric(14,8) rounds to nearest; a reservation must not fall below its cost)."""
    return value.quantize(Decimal("0.00000001"), rounding=ROUND_CEILING)


def text_request_usd(output_tokens: int, price_in: Decimal, price_out: Decimal) -> Decimal:
    return ceil8((INPUT_BOUND_TOKENS * price_in + output_tokens * price_out) / Decimal(1_000_000))


# --- admission of text and speech-to-text (the LLM host) -----------------------------------------------------------

def _audio_clips(body: dict) -> list[str]:
    clips: list[str] = []
    for message in body.get("messages", []) if isinstance(body.get("messages"), list) else []:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "input_audio":
                    data = part.get("input_audio", {}).get("data") if isinstance(part.get("input_audio"), dict) else None
                    clips.append(data if isinstance(data, str) else "")
    return clips


def _wav_pcm(wav: bytes) -> tuple[bytes, int]:
    """The PCM and sample rate of a canonical WAV (RIFF, one 'data' chunk right after the 44-byte header)."""
    if len(wav) < WAV_HEADER_BYTES or wav[0:4] != b"RIFF" or wav[8:12] != b"WAVE" or wav[36:40] != b"data":
        raise AcceptanceRefused("audio is not a canonical WAV the guard can measure")
    rate = struct.unpack("<I", wav[24:28])[0]
    data_size = struct.unpack("<I", wav[40:44])[0]
    pcm = wav[WAV_HEADER_BYTES:WAV_HEADER_BYTES + data_size]
    if rate <= 0 or len(pcm) != data_size:
        raise AcceptanceRefused("audio header does not match its payload")
    return pcm, rate


def admit_llm_request(*, wire_bytes: int, body: dict) -> None:
    """Refuses a text or speech-to-text request of the run before it is sent. Raises AcceptanceRefused."""
    if not max_tokens_ok(body.get("max_tokens")):
        raise AcceptanceRefused("max_tokens is missing or above the output bound; the request was not sent")
    clips = _audio_clips(body)
    if not clips:
        if wire_bytes > INPUT_BOUND_TOKENS:
            raise AcceptanceRefused("prompt is above the input bound; the request was not sent")
        return
    if len(clips) != 1:
        raise AcceptanceRefused("a speech request carries exactly one clip; the request was not sent")
    try:
        wav = base64.b64decode(clips[0], validate=True)
    except (ValueError, TypeError) as exc:
        raise AcceptanceRefused("audio is not valid base64; the request was not sent") from exc
    pcm, rate = _wav_pcm(wav)
    seconds = len(pcm) / (2 * rate)
    if seconds > STT_MAX_SECONDS:
        raise AcceptanceRefused("audio is longer than the learner-turn bound; the request was not sent")
    text_bytes = wire_bytes - len(clips[0])  # the body without the audio payload
    if text_bytes + math.ceil(seconds * AUDIO_TOKENS_PER_SECOND) > INPUT_BOUND_TOKENS:
        raise AcceptanceRefused("prompt and audio are above the input bound; the request was not sent")


# --- admission of speech synthesis and pronunciation assessment (Azure) --------------------------------------------

def admit_tts(*, text_chars: int, ssml_chars: int) -> Decimal:
    if text_chars > TTS_MAX_TEXT_CHARS:
        raise AcceptanceRefused("text is above the synthesis bound; the request was not sent")
    if ssml_chars > TTS_BILLED_CHARS:
        raise AcceptanceRefused("SSML is above the reserved billed size; the request was not sent")
    return ceil8(Decimal(ssml_chars) * AZURE_TTS_PER_MILLION_CHARS / Decimal(1_000_000))


def admit_pa(*, pcm_bytes: int, language: str) -> Decimal:
    seconds = pcm_bytes / PCM_BYTES_PER_SECOND
    if pcm_bytes <= 0 or seconds > PA_MAX_SECONDS:
        raise AcceptanceRefused("audio is outside the shadowing bound; the request was not sent")
    milliseconds = math.ceil(seconds * 1000)
    rate = AZURE_STT_PER_HOUR + (AZURE_PA_PROSODY_PER_HOUR if language == "en" else Decimal(0))
    return ceil8(Decimal(milliseconds) * rate / Decimal(3600 * 1000))


# --- configuration and the evidence journal -------------------------------------------------------------------------

@dataclass
class _State:
    run_id: uuid.UUID
    cap_usd: float
    journal: Path | None
    scope: ScopeBudget
    events: list[dict[str, Any]] = field(default_factory=list)


_STATE: _State | None = None


def configure(*, run_id: str, cap_usd: float, journal_path: str) -> ScopeBudget:
    """Switches the run on for this process. Every AI and speech request of the process is charged to the run's scope,
    and Celery publishes and consumes on the run's own queue with no beat schedule: the shared database's intents, and the
    periodic reconciler that re-dispatches them, stay with the deployments that own them."""
    global _STATE
    from app.platform.celery import celery_app

    key = uuid.UUID(run_id)
    scope = ScopeBudget(kind=KIND, key=key, valid=True)
    with _LOCK:
        global _CELERY_BASE
        if _CELERY_BASE is None:
            _CELERY_BASE = {"task_default_queue": celery_app.conf.task_default_queue,
                            "beat_schedule": dict(celery_app.conf.beat_schedule or {})}
        celery_app.conf.task_default_queue = queue_name(run_id)
        celery_app.conf.beat_schedule = {}
        _STATE = _State(run_id=key, cap_usd=cap_usd, journal=Path(journal_path) if journal_path else None, scope=scope)
    set_acceptance_scope(scope)
    return scope


def reset() -> None:
    """Switches the run off in this process (tests and rollback): the default scope goes, and the Celery settings this
    process had before the run come back."""
    global _STATE, _CELERY_BASE
    from app.platform.celery import celery_app

    with _LOCK:
        _STATE = None
        if _CELERY_BASE is not None:
            celery_app.conf.task_default_queue = _CELERY_BASE["task_default_queue"]
            celery_app.conf.beat_schedule = _CELERY_BASE["beat_schedule"]
            _CELERY_BASE = None
    set_acceptance_scope(None)


def configure_from_settings(settings: Any) -> ScopeBudget | None:
    run_id = getattr(settings, "ACCEPTANCE_RUN_ID", "")
    if not run_id:
        reset()
        return None
    return configure(run_id=run_id, cap_usd=float(settings.ACCEPTANCE_CAP_USD),
                     journal_path=getattr(settings, "ACCEPTANCE_JOURNAL_PATH", ""))


def is_enabled() -> bool:
    return _STATE is not None


def cap_usd() -> float:
    if _STATE is None:
        raise AcceptanceRefused("the acceptance run is not configured in this process")
    return _STATE.cap_usd


def scope_key() -> uuid.UUID:
    if _STATE is None:
        raise AcceptanceRefused("the acceptance run is not configured in this process")
    return _STATE.run_id


def record(event: str, **fields: Any) -> None:
    """Append one line to the run's journal, fsynced. A no-op when the run is off. Journal failure raises: the caller
    must not send a request whose intent it could not record."""
    if _STATE is None:
        return
    line = {"run_id": str(_STATE.run_id), "event": event, **fields}
    with _LOCK:
        _STATE.events.append(line)
        if _STATE.journal is not None:
            _STATE.journal.parent.mkdir(parents=True, exist_ok=True)
            with _STATE.journal.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(line, default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())


def events() -> list[dict[str, Any]]:
    return [] if _STATE is None else list(_STATE.events)
