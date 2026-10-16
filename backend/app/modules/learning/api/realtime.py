"""Realtime voice companion WebSocket (ADR-022).

Protocol: the client's first text message is {"type": "auth", "token": "<access token>"} (browsers
cannot set headers on a WebSocket, and a token in the URL would reach logs), then {"type": "start",
"entry": ..., "library_item_id": ..., "day": ...}; after {"type": "ready"} it streams binary 16 kHz
16-bit mono PCM and may send {"type": "end"}. The server sends binary PCM for the companion's speech
and JSON events: transcript, turn_complete, interrupted, ended, error.
"""
import json

from fastapi import APIRouter, Depends, WebSocket

from app.bootstrap.wiring.realtime import get_realtime_companion_service
from app.modules.learning.application.realtime import RealtimeCompanionService

router = APIRouter()


class _WebSocketChannel:
    def __init__(self, websocket: WebSocket):
        self.websocket = websocket

    async def receive(self):
        try:
            message = await self.websocket.receive()
        except RuntimeError:
            return "closed", None
        if message.get("type") == "websocket.disconnect":
            return "closed", None
        if message.get("bytes") is not None:
            return "bytes", message["bytes"]
        if message.get("text") is not None:
            return "text", message["text"]
        return "closed", None

    async def send_json(self, message: dict) -> None:
        await self.websocket.send_text(json.dumps(message, ensure_ascii=False))

    async def send_bytes(self, data: bytes) -> None:
        await self.websocket.send_bytes(data)

    async def close(self, code: int) -> None:
        await self.websocket.close(code)


@router.websocket("/learner/me/companion/realtime")
async def companion_realtime(
    websocket: WebSocket,
    service: RealtimeCompanionService = Depends(get_realtime_companion_service),
):
    await websocket.accept()
    await service.run(_WebSocketChannel(websocket))
