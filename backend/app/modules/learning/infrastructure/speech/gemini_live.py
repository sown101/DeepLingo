"""Gemini Live (native audio) on Vertex AI, behind the learning RealtimeVoice port (ADR-022).

A documented exception to the OpenAI-compatible provider path: the Live API is a bidirectional
WebSocket. Authentication uses Application Default Credentials (the VM's service account); no key is
configured and nothing reaches clients. Message shapes were checked in the G6.1 trial.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import AsyncIterator, Callable

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from app.modules.learning.application.realtime import (
    AudioOut,
    Interrupted,
    RealtimeEvent,
    RealtimeUnavailable,
    TranscriptPiece,
    TurnComplete,
)
from app.modules.learning.domain.realtime import INPUT_SAMPLE_RATE

SETUP_TIMEOUT_S = 15
DEFAULT_OUTPUT_RATE = 24_000
_RATE = re.compile(r"rate=(\d+)")


def adc_token(project: str) -> str:
    """A short-lived OAuth token from Application Default Credentials (blocking; call in a thread)."""
    import google.auth
    import google.auth.transport.requests

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"],
                                         quota_project_id=project)
    credentials.refresh(google.auth.transport.requests.Request())
    return credentials.token


def parse_server_message(message: dict) -> list[RealtimeEvent]:
    """Provider message -> relay events, in order. Unknown fields are ignored."""
    events: list[RealtimeEvent] = []
    content = message.get("serverContent") or {}
    for part in (content.get("modelTurn") or {}).get("parts", []):
        data = part.get("inlineData") or {}
        if data.get("data"):
            match = _RATE.search(data.get("mimeType", ""))
            events.append(AudioOut(pcm=base64.b64decode(data["data"]),
                                   sample_rate=int(match.group(1)) if match else DEFAULT_OUTPUT_RATE))
    learner = (content.get("inputTranscription") or {}).get("text")
    if learner:
        events.append(TranscriptPiece(role="learner", text=learner))
    companion = (content.get("outputTranscription") or {}).get("text")
    if companion:
        events.append(TranscriptPiece(role="companion", text=companion))
    if content.get("interrupted"):
        events.append(Interrupted())
    if content.get("turnComplete"):
        events.append(TurnComplete())
    return events


class GeminiLiveConnection:
    def __init__(self, ws):
        self.ws = ws

    async def send_audio(self, pcm: bytes) -> None:
        try:
            await self.ws.send(json.dumps({"realtimeInput": {"audio": {
                "data": base64.b64encode(pcm).decode("ascii"), "mimeType": f"audio/pcm;rate={INPUT_SAMPLE_RATE}"}}}))
        except WebSocketException as exc:
            raise RealtimeUnavailable("provider closed") from exc

    async def events(self) -> AsyncIterator[RealtimeEvent]:
        try:
            async for raw in self.ws:
                for event in parse_server_message(json.loads(raw)):
                    yield event
        except WebSocketException as exc:
            raise RealtimeUnavailable("provider closed") from exc

    async def close(self) -> None:
        try:
            await self.ws.close()
        except Exception:
            pass


class GeminiLiveVoice:
    def __init__(self, *, project: str, region: str, model: str,
                 token_provider: Callable[[str], str] = adc_token):
        self.project = project
        self.region = region
        self.model_name = model
        self.token_provider = token_provider

    def _url(self) -> str:
        host = "aiplatform.googleapis.com" if self.region == "global" else f"{self.region}-aiplatform.googleapis.com"
        return f"wss://{host}/ws/google.cloud.aiplatform.v1.LlmBidiService/BidiGenerateContent"

    async def open(self, *, language_code: str, instruction: str, silence_ms: int) -> GeminiLiveConnection:
        try:
            token = await asyncio.to_thread(self.token_provider, self.project)
            ws = await connect(self._url(), additional_headers={"Authorization": f"Bearer {token}"},
                               max_size=None, open_timeout=SETUP_TIMEOUT_S)
            await ws.send(json.dumps({"setup": {
                "model": f"projects/{self.project}/locations/{self.region}/publishers/google/models/{self.model_name}",
                "generationConfig": {"responseModalities": ["AUDIO"]},
                "systemInstruction": {"parts": [{"text": instruction}]},
                "inputAudioTranscription": {}, "outputAudioTranscription": {},
                "realtimeInputConfig": {"automaticActivityDetection": {"silenceDurationMs": silence_ms}},
            }}))
            reply = json.loads(await asyncio.wait_for(ws.recv(), SETUP_TIMEOUT_S))
        except (OSError, WebSocketException, asyncio.TimeoutError, ValueError) as exc:
            raise RealtimeUnavailable("provider setup failed") from exc
        if "setupComplete" not in reply:
            await ws.close()
            raise RealtimeUnavailable("provider setup refused")
        connection = GeminiLiveConnection(ws)
        # The companion speaks first, as in the turn-based mode.
        await ws.send(json.dumps({"clientContent": {"turns": [{"role": "user", "parts": [{"text":
            "(The learner just joined. Greet them briefly and ask one easy question about the topic.)"}]}],
            "turnComplete": True}}))
        return connection
