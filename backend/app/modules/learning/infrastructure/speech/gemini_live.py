"""Gemini Live (native audio) on Vertex AI, behind the learning RealtimeVoice port.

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
    ToolCall,
    TranscriptPiece,
    TurnComplete,
)
from app.modules.activity.contracts import ACTIVITY_KINDS
from app.modules.learner.contracts import ERROR_TYPE_CODES, SIGNAL_CODES
from app.modules.learning.domain.realtime import INPUT_SAMPLE_RATE
from app.modules.learning.domain.roleplay import SCENARIOS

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


def _string(description: str) -> dict:
    return {"type": "STRING", "description": description}


# The only functions the model may call; the server validates every argument.
TOOLS = [{"functionDeclarations": [
    {"name": "show_correction", "description": "Show the learner a correction of what they just said.",
     "parameters": {"type": "OBJECT", "properties": {
         "quote": _string("The learner's words, copied exactly from what they just said."),
         "suggestion": _string("The corrected form."),
         "note": _string("A short note in the support language inviting them to try again."),
         "error_type": {"type": "STRING", "description": "The kind of grammar mistake, when it is one of these.",
                        "enum": sorted(ERROR_TYPE_CODES)}},
         "required": ["quote", "suggestion", "note"]}},
    {"name": "explain_grammar", "description": "Explain the grammar of the learner's last sentence, when they asked.",
     "parameters": {"type": "OBJECT", "properties": {
         "explanation": _string("The rule in a few short sentences, in the support language."),
         "example": _string("One short example sentence in the learning language."),
         "grammar_point": _string("A key from the reference grammar points in the app's cue, only when it is "
                                  "exactly the rule. Leave out otherwise.")},
         "required": ["explanation"]}},
    {"name": "show_natural", "description": "Show more natural ways to say the learner's last sentence, when they asked.",
     "parameters": {"type": "OBJECT", "properties": {
         "options": {"type": "ARRAY", "description": "Up to three more natural ways to say it.", "items": {
             "type": "OBJECT", "properties": {
                 "sentence": _string("One natural sentence in the learning language."),
                 "explanation": _string("A short explanation in the support language.")},
             "required": ["sentence", "explanation"]}}},
         "required": ["options"]}},
    {"name": "show_hint", "description": "Show the learner a hint for answering your last question.",
     "parameters": {"type": "OBJECT", "properties": {
         "question": _string("A guiding question in the support language."),
         "words": {"type": "ARRAY", "items": {"type": "STRING"},
                   "description": "Up to three of the listed words the learner could use."},
         "frame": _string("A sentence frame in the learning language with ___ for the learner's words."),
         "frame_reason": _string("Why the frame works, in the support language."),
         "model_sentence": _string("One model answer in the learning language.")}}},
    {"name": "show_suggestions", "description": "Show the learner a few things they could say, when they asked for ideas.",
     "parameters": {"type": "OBJECT", "properties": {
         "suggestions": {"type": "ARRAY", "description": "Up to three different things they could say.", "items": {
             "type": "OBJECT", "properties": {
                 "sentence": _string("One short sentence in the learning language."),
                 "explanation": _string("A short explanation in the support language.")},
             "required": ["sentence", "explanation"]}}},
         "required": ["suggestions"]}},
    {"name": "note_interest", "description": "Quietly note a topic the learner said they like. Never shown.",
     "parameters": {"type": "OBJECT", "properties": {
         "topic": {"type": "STRING", "description": "The closest topic group.",
                   "enum": sorted(SIGNAL_CODES["topic"])}}, "required": ["topic"]}},
    {"name": "note_goal", "description": "Quietly note what the learner said they are learning for. Never shown.",
     "parameters": {"type": "OBJECT", "properties": {
         "goal": {"type": "STRING", "description": "The closest goal.", "enum": sorted(SIGNAL_CODES["goal"])}},
         "required": ["goal"]}},
    {"name": "show_tasks", "description": "Show the learner what they could do today. Once, right after your greeting.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "start_roleplay", "description": "Start a roleplay here, when the learner asks for one.",
     "parameters": {"type": "OBJECT", "properties": {
         "scenario": {"type": "STRING", "description": "The situation.", "enum": sorted(item.id for item in SCENARIOS)},
         "swap_roles": {"type": "BOOLEAN", "description": "True when the learner wants the other role."}},
         "required": ["scenario"]}},
    {"name": "offer_activity", "description": "Show a button to another screen, when the learner asks for that activity.",
     "parameters": {"type": "OBJECT", "properties": {
         "kind": {"type": "STRING", "enum": ["grammar", "notebook", "review"]}}, "required": ["kind"]}},
    {"name": "get_recent_activity", "description": "Read what the learner recently did in this language "
     "(results of exercises, lookups, speaking). Use it when they ask what they did or what to practise. "
     "Short and capped.",
     "parameters": {"type": "OBJECT", "properties": {
         "kind": {"type": "STRING", "description": "Only this kind of activity. Leave out for all.",
                  "enum": sorted(ACTIVITY_KINDS)},
         "limit": {"type": "INTEGER", "description": "How many, at most 10."}}}},
    {"name": "create_study_request", "description": "Ask the learner to practise one grammar point or word "
     "again; it appears in their app. At most three per conversation; the server checks the item exists.",
     "parameters": {"type": "OBJECT", "properties": {
         "kind": {"type": "STRING", "enum": ["grammar_redo", "word_review"]},
         "item": _string("For grammar_redo a key from the reference grammar points; for word_review the id of "
                         "a word from the app's cue."),
         "reason": _string("One short reason in the support language.")}, "required": ["kind", "item"]}},
    {"name": "lookup_word", "description": "Look up the dictionary meaning of a word the learner asked about.",
     "parameters": {"type": "OBJECT", "properties": {
         "word": _string("The word exactly as the learner said it.")}, "required": ["word"]}},
]}]


def parse_server_message(message: dict) -> list[RealtimeEvent]:
    """Provider message -> relay events, in order. Unknown fields are ignored."""
    events: list[RealtimeEvent] = []
    for call in (message.get("toolCall") or {}).get("functionCalls", []):
        if isinstance(call, dict) and call.get("id") and call.get("name"):
            events.append(ToolCall(id=str(call["id"]), name=str(call["name"]), args=call.get("args") or {}))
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


# Every turn is billed for the whole context window, so old audio is evicted: about two minutes of talk stay.
CONTEXT_TRIGGER_TOKENS = 6000
CONTEXT_TARGET_TOKENS = 3000


class GeminiLiveConnection:
    def __init__(self, ws):
        self.ws = ws

    async def send_audio(self, pcm: bytes) -> None:
        try:
            await self.ws.send(json.dumps({"realtimeInput": {"audio": {
                "data": base64.b64encode(pcm).decode("ascii"), "mimeType": f"audio/pcm;rate={INPUT_SAMPLE_RATE}"}}}))
        except WebSocketException as exc:
            raise RealtimeUnavailable("provider closed") from exc

    async def send_tool_response(self, call_id: str, name: str, response: dict) -> None:
        await self._send({"toolResponse": {"functionResponses": [
            {"id": call_id, "name": name, "response": response}]}})

    async def send_text(self, text: str) -> None:
        await self._send({"clientContent": {"turns": [{"role": "user", "parts": [{"text": text}]}],
                                            "turnComplete": True}})

    async def _send(self, message: dict) -> None:
        try:
            await self.ws.send(json.dumps(message))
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
                "contextWindowCompression": {"triggerTokens": CONTEXT_TRIGGER_TOKENS,
                                             "slidingWindow": {"targetTokens": CONTEXT_TARGET_TOKENS}},
                "tools": TOOLS,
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
