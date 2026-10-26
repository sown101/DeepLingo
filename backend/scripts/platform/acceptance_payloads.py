"""Measure the request payloads of the real M1 builders for synthetic EN and ZH inputs, offline.

Each path runs its production code: the prompt builders, the response models, the provider methods, the speech clients.
Only the HTTP transport is replaced by a MockTransport that records the request and returns a fixed reply. No network, no
provider, no configuration secret is read: the provider is constructed with a placeholder key and the Gemini endpoint.

What is measured per request: the wire size of the body, the wire size of the text part (the audio base64 excluded), the
audio seconds and the characters the request carries, and the output cap it asks for. The reservation is then computed by
the production function `reservation_usd` with the acceptance price table; `ceil8` rounds it up to the ledger's 1e-8 unit.
"""
from __future__ import annotations

import base64
import json
import math
import struct
from dataclasses import dataclass
from decimal import Decimal

import httpx
from openai import OpenAI

from app.modules.content.application.prompts import build_region_questions_prompt
from app.modules.content.infrastructure.llm_region_questions import OpenAICompatibleRegionQuestionProvider
from app.modules.learning.application.companion_prompts import (
    COMPANION_SYSTEM_PROMPT,
    CompanionTurnOutput,
    build_companion_turn_prompt,
)
from app.modules.learning.application.speaking_prompts import TranscriptionOutput
from app.modules.learning.application.speech_transcription import SpeechTranscriber
from app.modules.learning.domain.companion import CompanionItem, CompanionMessage, level_policy
from app.modules.learning.domain.speech_audio import SpeechAudio
from app.modules.learning.infrastructure.speech.azure_pronunciation import AzurePronunciationAssessor
from app.modules.learning.infrastructure.speech.azure_tts import AzureSpeechSynthesizer
from app.platform.llm.cost_recording import reservation_usd
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider
from app.platform.llm.pricing import ModelBound, ModelPrice

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
MODEL = "gemini-3.5-flash-lite"
PLACEHOLDER_KEY = "offline-measurement-key"
AZURE_REGION = "eastasia"
SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2

# The acceptance price table (process configuration of the run, not shared configuration). Input is the guard's bound,
# output the largest output cap any path asks for.
INPUT_BOUND_TOKENS = 8000
OUTPUT_BOUND_TOKENS = 2000
PRICE = ModelPrice(MODEL, 0.30, 2.50, "gemini-2026-10-20")
ACCEPTANCE_BOUND = ModelBound(PRICE, INPUT_BOUND_TOKENS, OUTPUT_BOUND_TOKENS)

# Azure prices (official page, checked 2026-10-24) and the code's own bounds.
AZURE_TTS_PER_MILLION_CHARS = Decimal("15")
AZURE_STT_PER_HOUR = Decimal("1.00")
AZURE_PA_PROSODY_PER_HOUR = Decimal("0.30")


def ceil8(value: float) -> float:
    """Round up to the ledger's 1e-8 unit: a reservation is never rounded below the value it protects."""
    return math.ceil(value * 1e8 - 1e-9) / 1e8


def _completion_reply() -> httpx.Response:
    body = {"id": "measurement", "object": "chat.completion", "created": 0, "model": MODEL,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    return httpx.Response(200, json=body)


class Recorder:
    """Keeps every request the transport receives, and answers each with the same fixed reply."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return _completion_reply()

    def last(self) -> httpx.Request:
        return self.requests[-1]


def _llm_provider(recorder: Recorder) -> OpenAICompatibleLLMProvider:
    provider = OpenAICompatibleLLMProvider(api_key=PLACEHOLDER_KEY, base_url=BASE_URL, model_name=MODEL)
    provider.client = OpenAI(api_key=PLACEHOLDER_KEY, base_url=BASE_URL, max_retries=0,
                             http_client=httpx.Client(transport=httpx.MockTransport(recorder.handle)))
    return provider


def _body(request: httpx.Request) -> dict:
    return json.loads(request.content)


def _text_bytes(body: dict) -> int:
    """Wire size of the body with the audio payload removed: the bytes that stand for text tokens."""
    stripped = json.loads(json.dumps(body))
    for message in stripped.get("messages", []):
        content = message.get("content")
        if isinstance(content, list):
            for part in content:
                if part.get("type") == "input_audio":
                    part["input_audio"]["data"] = ""
    return len(json.dumps(stripped, ensure_ascii=False).encode("utf-8"))


@dataclass(frozen=True)
class Measured:
    path: str
    wire_bytes: int
    text_bytes: int
    max_tokens: int | None
    audio_seconds: float
    chars: int
    reservation_usd: float


def _reserve(body: dict) -> float:
    return ceil8(reservation_usd(ACCEPTANCE_BOUND, body))


def _text_request(path: str, call) -> Measured:
    recorder = Recorder()
    provider = _llm_provider(recorder)
    try:
        call(provider)
    except Exception:  # the reply is a placeholder: parsing may fail after the request was captured
        pass
    request = recorder.last()
    body = _body(request)
    return Measured(path, len(request.content), _text_bytes(body), body.get("max_tokens"), 0.0, 0,
                    _reserve(body))


def pcm_seconds(pcm: bytes) -> float:
    return len(pcm) / (BYTES_PER_SAMPLE * SAMPLE_RATE)


def synthetic_items(language: str) -> list[CompanionItem]:
    words = ("苹果", "学习", "今天") if language == "zh" else ("apple", "learn", "today")
    return [CompanionItem(item_id=f"i{n}", text=w, meaning="meaning", forms=(w,), practiced=n == 0)
            for n, w in enumerate(words)]


def synthetic_sentences(language: str) -> list[tuple[str, str]]:
    base = "我今天去学校学习中文。" if language == "zh" else "Today I went to school to learn English."
    return [(f"s{n}", base) for n in range(10)]


def companion_turn(language: str) -> Measured:
    support = "en" if language == "zh" else "zh"
    history = [CompanionMessage(role="companion", text="你好，今天想练习什么？" if language == "zh" else "Hello, what shall we practise?"),
               CompanionMessage(role="learner", text="我想学习。" if language == "zh" else "I want to learn.")]
    prompt = build_companion_turn_prompt(
        learning_language=language, support_language=support, policy=level_policy(language), topic="a short video",
        topic_excerpt="synthetic topic excerpt", items=synthetic_items(language), history=history,
        learner_said="synthetic learner speech")
    return _text_request(f"companion_turn_{language}", lambda p: p.generate_structured(
        prompt, CompanionTurnOutput, system_prompt=COMPANION_SYSTEM_PROMPT, temperature=0.5, max_tokens=1500))


def region_questions(language: str) -> Measured:
    support = "zh" if language == "en" else "en"
    prompt = build_region_questions_prompt(source_language=language, support_language=support,
                                           sentences=synthetic_sentences(language), max_questions=5)
    recorder = Recorder()
    provider = OpenAICompatibleRegionQuestionProvider(api_key=PLACEHOLDER_KEY, base_url=BASE_URL, model_name=MODEL)
    provider.provider.client = OpenAI(api_key=PLACEHOLDER_KEY, base_url=BASE_URL, max_retries=0,
                                      http_client=httpx.Client(transport=httpx.MockTransport(recorder.handle)))
    try:
        provider.generate(prompt)
    except Exception:
        pass
    request = recorder.last()
    body = _body(request)
    return Measured(f"region_questions_{language}", len(request.content), _text_bytes(body), body.get("max_tokens"),
                    0.0, 0, _reserve(body))


def speech_to_text(language: str, seconds: int) -> Measured:
    recorder = Recorder()
    provider = _llm_provider(recorder)
    audio = SpeechAudio(pcm=b"\x00" * (seconds * SAMPLE_RATE * BYTES_PER_SAMPLE), sample_rate=SAMPLE_RATE)
    try:
        SpeechTranscriber(provider).transcribe(audio, language_code=language)
    except Exception:
        pass
    request = recorder.last()
    body = _body(request)
    return Measured(f"stt_{language}_{seconds}s", len(request.content), _text_bytes(body), body.get("max_tokens"),
                    pcm_seconds(audio.pcm), 0, _reserve(body))


def text_to_speech(language: str) -> Measured:
    recorder = Recorder()
    tts = AzureSpeechSynthesizer(key=PLACEHOLDER_KEY, region=AZURE_REGION,
                                 client=httpx.Client(transport=httpx.MockTransport(
                                     lambda r: (recorder.requests.append(r), httpx.Response(200, content=b"ID3"))[1])))
    text = ("中文" * 300) if language == "zh" else ("word " * 120).strip()  # 600 characters, the bound
    try:
        tts.synthesize(text, language_code=language)
    except Exception:
        pass
    request = recorder.requests[-1]
    ssml = request.content.decode("utf-8")
    billed_chars = len(ssml)  # conservative: the whole SSML, markup included, until the billing unit is confirmed
    return Measured(f"tts_{language}", len(request.content), len(request.content), None, 0.0, billed_chars,
                    ceil8(float(Decimal(billed_chars) * AZURE_TTS_PER_MILLION_CHARS / Decimal(1_000_000))))


def pronunciation(language: str, seconds: int) -> Measured:
    recorder = Recorder()
    assessor = AzurePronunciationAssessor(key=PLACEHOLDER_KEY, region=AZURE_REGION,
                                          client=httpx.Client(transport=httpx.MockTransport(
                                              lambda r: (recorder.requests.append(r), httpx.Response(200, json={}))[1])))
    audio = SpeechAudio(pcm=b"\x00" * (seconds * SAMPLE_RATE * BYTES_PER_SAMPLE), sample_rate=SAMPLE_RATE)
    try:
        assessor.assess(audio, reference_text="reference", language_code=language)
    except Exception:
        pass
    request = recorder.requests[-1]
    rate = AZURE_STT_PER_HOUR + (AZURE_PA_PROSODY_PER_HOUR if language == "en" else Decimal(0))
    seconds_billed = Decimal(pcm_seconds(audio.pcm))
    return Measured(f"pa_{language}_{seconds}s", len(request.content), len(request.headers.get("pronunciation-assessment", "")),
                    None, float(seconds_billed), 0,
                    ceil8(float(seconds_billed * rate / Decimal(3600))))


def pronunciation_config(language: str) -> dict:
    """The decoded Pronunciation-Assessment header the production path sends for a language."""
    recorder = Recorder()
    assessor = AzurePronunciationAssessor(key=PLACEHOLDER_KEY, region=AZURE_REGION,
                                          client=httpx.Client(transport=httpx.MockTransport(
                                              lambda r: (recorder.requests.append(r), httpx.Response(200, json={}))[1])))
    audio = SpeechAudio(pcm=b"\x00" * (SAMPLE_RATE * BYTES_PER_SAMPLE), sample_rate=SAMPLE_RATE)
    try:
        assessor.assess(audio, reference_text="reference", language_code=language)
    except Exception:
        pass
    header = recorder.requests[-1].headers["pronunciation-assessment"]
    return json.loads(base64.b64decode(header))


def measure_all() -> dict:
    out = {}
    for language in ("en", "zh"):
        out[language] = {
            "companion_turn": companion_turn(language),
            "region_questions": region_questions(language),
            "stt_15s": speech_to_text(language, 15),
            "tts_600_chars": text_to_speech(language),
            "pa_15s": pronunciation(language, 15),
            "pa_60s": pronunciation(language, 60),
        }
    return out


def main() -> None:
    result = measure_all()
    print(json.dumps({lang: {k: v.__dict__ for k, v in parts.items()} for lang, parts in result.items()},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
