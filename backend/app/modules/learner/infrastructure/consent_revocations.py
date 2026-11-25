"""Notify running Live sessions after a persisted voice-consent revocation."""
from __future__ import annotations

import logging
from uuid import UUID

from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


def _channel(learner_id: UUID) -> str:
    return f"deeplingo:voice-consent:revoked:{learner_id}"


class RedisConsentRevocations:
    def __init__(self, client: Redis, url: str):
        self.client = client
        self.url = url

    def publish(self, learner_id: UUID) -> None:
        try:
            self.client.publish(_channel(learner_id), "revoked")
        except (RedisError, OSError) as exc:
            logger.warning("voice revocation notification unavailable error=%s", type(exc).__name__)

    async def wait(self, learner_id: UUID) -> None:
        async with AsyncRedis.from_url(self.url, socket_connect_timeout=0.5) as client:
            async with client.pubsub() as messages:
                await messages.subscribe(_channel(learner_id))
                async for message in messages.listen():
                    if message["type"] == "message":
                        return
