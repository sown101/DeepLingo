"""Realtime voice companion WebSocket.

Protocol: the client's first text message is {"type": "auth", "token": "<access token>"} (browsers
cannot set headers on a WebSocket, and a token in the URL would reach logs), then {"type": "start",
"entry": ..., "library_item_id": ..., "day": ...}; after {"type": "ready"} it streams binary 16 kHz
16-bit mono PCM and may send {"type": "end"}. The server sends binary PCM for the companion's speech
and JSON events: transcript, turn_complete, interrupted, ended, error.
"""
import json
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.bootstrap.wiring.session_events import get_session_events_service, get_speaking_history_service
from app.modules.learning.application.speaking_history import (
    HistoryVideoNotFound, InvalidHistoryCursor, SpeakingHistoryPage, SpeakingHistoryService,
)

from app.bootstrap.wiring.realtime import get_realtime_companion_service
from app.modules.learning.application.realtime import RealtimeCompanionService

router = APIRouter()


@router.get("/learner/me/speaking-sessions", response_model=SpeakingHistoryPage)
def speaking_history(
    response: Response,
    language_code: Literal["en", "zh"] | None = None,
    library_item_id: UUID | None = None,
    cursor: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=20, ge=1, le=50),
    user: CurrentUser = Depends(require_authenticated_user),
    service: SpeakingHistoryService = Depends(get_speaking_history_service),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        return service.list(user.id, language_code=language_code, library_item_id=library_item_id,
                            cursor=cursor, limit=limit)
    except InvalidHistoryCursor as exc:
        raise HTTPException(422, detail={"code": "invalid_speaking_history_cursor"}) from exc
    except HistoryVideoNotFound as exc:
        raise HTTPException(404, detail={"code": "library_item_not_found"}) from exc
    except Exception as exc:
        raise HTTPException(503, detail={"code": "speaking_history_unavailable"}) from exc


@router.get("/learner/me/speaking-sessions/{session_id}")
def speaking_session_result(session_id: UUID, user: CurrentUser = Depends(require_authenticated_user),
                            service=Depends(get_session_events_service)):
    result = service.result(user.id, session_id) if service is not None else None
    if result is None:
        raise HTTPException(404, detail={"code": "speaking_session_not_found"})
    return result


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
