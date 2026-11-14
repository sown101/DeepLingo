"""HMAC-signed companion session tickets: session context without storage.

The ticket binds learner, languages, entry point, offered items, a bounded turn history
and a turn counter. Any change invalidates the signature. Consumed ticket IDs are kept in
a process-local memory until expiry so the same turn cannot be replayed; like the speaking
rate limiter, this is per process, not shared across replicas.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from typing import Callable
from uuid import UUID, uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.learning.application.agent.ports import CompanionTicket, InvalidCompanionTicket
from app.modules.learning.application.session_events import LearnerTurn
from app.modules.learning.domain.companion import (
    MAX_COMPANION_TICKET_CHARS,
    MAX_EXCERPT_CHARS,
    MAX_HISTORY_MESSAGES,
    MAX_ITEMS,
    MAX_MESSAGE_CHARS,
    MAX_REGION_EXCERPT_CHARS,
    MAX_REGION_LINES,
    MAX_TURNS,
    CompanionEntry,
    CompanionItem,
    CompanionMessage,
    RegionLine,
)

AUDIENCE = "deeplingo:speaking:companion"
ISSUER = "deeplingo-api"
MAX_TOKEN_CHARS = MAX_COMPANION_TICKET_CHARS


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64)
    t: str = Field(min_length=1, max_length=200)
    m: str | None = Field(default=None, max_length=200)
    f: list[str] = Field(default_factory=list, max_length=4)
    p: bool = False


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    r: str = Field(pattern="^(c|l)$")
    x: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class _RegionLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    r: str = Field(pattern="^s[0-9]{1,2}$")
    id: UUID
    a: int = Field(ge=0)
    b: int = Field(gt=0)


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    iss: str
    aud: str
    sub: UUID
    iat: int
    exp: int
    jti: str = Field(min_length=8, max_length=64)
    v: int
    lang: str = Field(min_length=2, max_length=16)
    sup: str = Field(min_length=2, max_length=16)
    entry: CompanionEntry
    lib: UUID | None = None
    topic: str = Field(min_length=1, max_length=300)
    items: list[_Item] = Field(max_length=MAX_ITEMS)
    hist: list[_Message] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)
    turn: int = Field(ge=0, le=MAX_TURNS)
    mem: bool = False
    notes: list[str] = Field(default_factory=list, max_length=8)
    used: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    ex: str | None = Field(default=None, max_length=max(MAX_EXCERPT_CHARS, MAX_REGION_EXCERPT_CHARS))
    reg: list[_RegionLine] = Field(default_factory=list, max_length=MAX_REGION_LINES)
    sid: UUID | None = None
    obs: list[LearnerTurn] = Field(default_factory=list, max_length=40)
    examples: list[str] = Field(default_factory=list, max_length=80)
    weak: list[str] = Field(default_factory=list, max_length=6)
    incomplete: bool = False
    speech_ms: int = Field(default=0, ge=0, le=600_000)
    began: int | None = None
    scenario: str | None = Field(default=None, max_length=40)
    swapped: bool = False
    rid: str | None = Field(default=None, max_length=80)
    hes: int = Field(default=0, ge=0, le=3)
    redo: list[str] = Field(default_factory=list, max_length=3)


class SignedCompanionTicketCodec:
    def __init__(self, secret: bytes, *, ttl_seconds: int = 1200,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        if len(secret) < 32:
            raise ValueError("Companion ticket secret must be at least 32 bytes")
        self._secret = secret
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock
        self._consumed: dict[str, float] = {}
        self._lock = threading.Lock()

    def issue(self, ticket: CompanionTicket) -> tuple[str, datetime]:
        now = self._clock()
        expires_at = min(now + self._ttl, ticket.started_at + timedelta(seconds=900))
        payload = {
            "iss": ISSUER, "aud": AUDIENCE, "sub": str(ticket.user_id),
            "iat": int(now.timestamp()), "exp": int(expires_at.timestamp()), "jti": uuid4().hex, "v": 1,
            "lang": ticket.language_code, "sup": ticket.support_language_code, "entry": ticket.entry.value,
            "lib": str(ticket.library_item_id) if ticket.library_item_id else None,
            "topic": ticket.topic[:300],
            "items": [{"id": item.item_id, "t": item.text[:200], "m": (item.meaning or None) and item.meaning[:200],
                       "f": list(item.forms)[:4], "p": item.practiced} for item in ticket.items],
            "hist": [{"r": "c" if message.role == "companion" else "l", "x": message.text[:MAX_MESSAGE_CHARS]}
                     for message in ticket.history],
            "turn": ticket.turn,
            "sid": str(ticket.session_id),
            "obs": [turn.model_dump(mode="json") for turn in ticket.observations],
            "examples": list(ticket.examples), "weak": list(ticket.weak_words),
            "incomplete": ticket.analysis_incomplete,
            "speech_ms": ticket.speech_ms,
            "began": int(ticket.started_at.timestamp()),
            "scenario": ticket.scenario_id, "swapped": ticket.swap_roles,
            "rid": ticket.region_id, "hes": ticket.hesitation, "redo": list(ticket.redo_points)[:3],
            "used": list(dict.fromkeys(ticket.used_item_ids))[:MAX_ITEMS],
            "ex": ticket.excerpt[:max(MAX_EXCERPT_CHARS, MAX_REGION_EXCERPT_CHARS)] if ticket.excerpt else None,
            "reg": [{"r": line.ref, "id": str(line.segment_id), "a": line.start_ms, "b": line.end_ms}
                    for line in ticket.region_lines[:MAX_REGION_LINES]],
        }
        token = jwt.encode(payload, self._secret, algorithm="HS256")
        # If evidence exceeds the ticket budget, drop it rather than give credit from partial context.
        if len(token) > MAX_TOKEN_CHARS and (payload["obs"] or payload["examples"]):
            payload.update(obs=[], examples=[], incomplete=True)
            token = jwt.encode(payload, self._secret, algorithm="HS256")
        while len(token) > MAX_TOKEN_CHARS and len(payload["hist"]) > 2:
            del payload["hist"][1]  # keep the opening; drop the oldest exchange first
            token = jwt.encode(payload, self._secret, algorithm="HS256")
        if len(token) > MAX_TOKEN_CHARS:
            raise InvalidCompanionTicket(f"Ticket of {len(token)} chars exceeds {MAX_TOKEN_CHARS}")
        return token, expires_at

    def read(self, token: str) -> CompanionTicket:
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidCompanionTicket("Malformed ticket")
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "aud", "iss", "jti"]},
            )
            payload = _Payload.model_validate(claims)
        except (jwt.PyJWTError, ValidationError) as exc:
            raise InvalidCompanionTicket("Invalid ticket") from exc
        if payload.v != 1:
            raise InvalidCompanionTicket("Unsupported ticket version")
        if payload.entry == CompanionEntry.VIDEO and payload.lib is None:
            raise InvalidCompanionTicket("Video ticket without video")
        with self._lock:
            if payload.jti in self._consumed:
                raise InvalidCompanionTicket("Ticket already used")
        return CompanionTicket(
            user_id=payload.sub, language_code=payload.lang, support_language_code=payload.sup,
            entry=payload.entry, library_item_id=payload.lib, topic=payload.topic,
            items=tuple(CompanionItem(item_id=item.id, text=item.t, meaning=item.m, forms=tuple(item.f),
                                      practiced=item.p) for item in payload.items),
            history=tuple(CompanionMessage(role="companion" if message.r == "c" else "learner", text=message.x)
                          for message in payload.hist),
            turn=payload.turn, ticket_id=f"{payload.jti}:{payload.exp}",
            session_id=payload.sid or uuid4(), observations=tuple(payload.obs), examples=tuple(payload.examples),
            weak_words=tuple(payload.weak), analysis_incomplete=payload.incomplete or payload.sid is None,
            speech_ms=payload.speech_ms,
            started_at=datetime.fromtimestamp(payload.began or payload.iat, UTC),
            scenario_id=payload.scenario, swap_roles=payload.swapped,
            region_id=payload.rid, hesitation=payload.hes, redo_points=tuple(payload.redo),
            used_item_ids=tuple(payload.used),
            excerpt=payload.ex,
            region_lines=tuple(RegionLine(ref=line.r, segment_id=str(line.id), start_ms=line.a, end_ms=line.b)
                               for line in payload.reg),
        )

    def consume(self, ticket: CompanionTicket) -> bool:
        jti, _, exp = ticket.ticket_id.partition(":")
        if not jti:
            return False
        now = self._clock().timestamp()
        with self._lock:
            for key in [key for key, expiry in self._consumed.items() if expiry < now]:
                del self._consumed[key]
            if jti in self._consumed:
                return False
            self._consumed[jti] = float(exp or now + self._ttl.total_seconds())
            return True
