"""HMAC-signed JAM tickets: request context without server storage (ADR-014).

A ticket binds the learner, languages, topic and hint matchers chosen at start.
Clients round-trip it opaquely; any change invalidates the signature.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Callable
from uuid import UUID, uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.learning.application.speaking_ports import InvalidJamTicket, JamTicket, JamTicketTooLarge
from app.modules.learning.domain.speaking import JamHintMatcher

AUDIENCE = "deeplingo:speaking:jam"
ISSUER = "deeplingo-api"
MAX_TOKEN_CHARS = 8192


class _Hint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64)
    f: list[str] = Field(min_length=1, max_length=4)
    t: list[str] = Field(default_factory=list, max_length=6)


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    iss: str
    aud: str
    sub: UUID
    iat: int
    exp: int
    jti: str
    v: int
    lang: str = Field(min_length=2, max_length=16)
    sup: str = Field(min_length=2, max_length=16)
    topic: str = Field(min_length=1, max_length=64)
    hints: list[_Hint] = Field(default_factory=list, max_length=8)


class SignedJamTicketCodec:
    def __init__(self, secret: bytes, *, ttl_seconds: int = 1200,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        if len(secret) < 32:
            raise ValueError("JAM ticket secret must be at least 32 bytes")
        self._secret = secret
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock

    def issue(self, ticket: JamTicket) -> tuple[str, datetime]:
        now = self._clock()
        expires_at = now + self._ttl
        payload = {
            "iss": ISSUER, "aud": AUDIENCE, "sub": str(ticket.user_id),
            "iat": int(now.timestamp()), "exp": int(expires_at.timestamp()), "jti": uuid4().hex, "v": 1,
            "lang": ticket.language_code, "sup": ticket.support_language_code, "topic": ticket.topic_id,
            "hints": [{"id": hint.hint_id, "f": list(hint.forms), "t": list(hint.triggers)}
                      for hint in ticket.hints],
        }
        token = jwt.encode(payload, self._secret, algorithm="HS256")
        if len(token) > MAX_TOKEN_CHARS:
            raise JamTicketTooLarge(f"Ticket of {len(token)} chars exceeds {MAX_TOKEN_CHARS}")
        return token, expires_at

    def read(self, token: str) -> JamTicket:
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS:
            raise InvalidJamTicket("Malformed ticket")
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
            payload = _Payload.model_validate(claims)
        except (jwt.PyJWTError, ValidationError) as exc:
            raise InvalidJamTicket("Invalid ticket") from exc
        if payload.v != 1:
            raise InvalidJamTicket("Unsupported ticket version")
        return JamTicket(
            user_id=payload.sub, language_code=payload.lang, support_language_code=payload.sup,
            topic_id=payload.topic,
            hints=tuple(JamHintMatcher(hint_id=hint.id, forms=tuple(hint.f), triggers=tuple(hint.t))
                        for hint in payload.hints),
        )
