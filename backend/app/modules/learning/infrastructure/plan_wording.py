"""Cache derived plan wording and coalesce generation per plan and support language."""
from __future__ import annotations

import json
import logging
from uuid import UUID, uuid4

from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_STORE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2], 'EX', 172800)
return 1
"""


class RedisPlanWording:
    def __init__(self, client):
        self.client = client

    @staticmethod
    def _key(user_id: UUID, plan_id: UUID, support_language: str) -> str:
        return f"deeplingo:plan-wording:v1:{user_id}:{plan_id}:{support_language}"

    def get(self, user_id: UUID, plan_id: UUID, support_language: str) -> tuple[str, dict[str, str]] | None:
        if self.client is None:
            return None
        try:
            raw = self.client.get(self._key(user_id, plan_id, support_language))
            if raw and raw[:1] in ("[", b"["):
                intro, reasons = json.loads(raw)
                if isinstance(intro, str) and isinstance(reasons, dict):
                    return intro, reasons
        except (RedisError, OSError, ValueError, TypeError) as exc:
            logger.warning("plan wording cache read failed error=%s", type(exc).__name__)
        return None

    def claim(self, user_id: UUID, plan_id: UUID, support_language: str) -> str | None:
        if self.client is None:
            return None
        token = str(uuid4())
        try:
            if self.client.set(self._key(user_id, plan_id, support_language), token, nx=True, ex=180):
                return token
        except (RedisError, OSError) as exc:
            logger.warning("plan wording claim unavailable error=%s", type(exc).__name__)
        return None

    def store(self, user_id: UUID, plan_id: UUID, support_language: str,
              token: str, intro: str, reasons: dict[str, str]) -> None:
        key = self._key(user_id, plan_id, support_language)
        try:
            self.client.eval(_STORE, 1, key, token, json.dumps([intro, reasons], ensure_ascii=False))
        except (RedisError, OSError) as exc:
            logger.warning("plan wording cache write failed error=%s", type(exc).__name__)
