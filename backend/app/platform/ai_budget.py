"""A daily cap on paid AI spend for the whole system (owner, 2026-11-18: "decide it from the sources").

Every paid call adds its estimated cost to a counter of the current UTC day; once the counter reaches
`AI_DAILY_BUDGET_USD`, new paid calls are refused until the next day. The counter lives in the Redis of
`REDIS_URL`, shared by the API and the worker; without Redis, or when Redis fails, this process counts alone.

Prices are list prices in USD (Google AI Studio pricing page, 2026-11-18; Azure Speech real-time recognition
plus pronunciation assessment as reported by Microsoft Q&A and third parties, the official page showing no
figure). They are estimates for a guard, not a bill: the text proxy may charge differently. A model missing
from the table is priced as an expensive one, so an unknown model reaches the cap sooner, never later.
"""
from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from functools import lru_cache

logger = logging.getLogger(__name__)

# USD per million tokens: (input, output including thinking).
TEXT_PRICES: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-live": (0.75, 4.50),
}
UNKNOWN_TEXT_PRICE = (1.25, 10.00)
LIVE_AUDIO_IN_PER_MINUTE = 0.005
LIVE_AUDIO_OUT_PER_MINUTE = 0.018
AZURE_SPEECH_PER_HOUR = 1.30  # real-time recognition 1.00 + pronunciation assessment 0.30
AZURE_TTS_PER_MILLION_CHARACTERS = 15.0  # neural voices, list price
MICRO = 1_000_000  # the counter holds micro-dollars


def text_cost(model: str, prompt_tokens: int, output_tokens: int) -> float:
    price_in, price_out = TEXT_PRICES.get(model, UNKNOWN_TEXT_PRICE)
    return (max(0, prompt_tokens) * price_in + max(0, output_tokens) * price_out) / 1_000_000


def live_cost(audio_in_seconds: float, audio_out_seconds: float) -> float:
    return (max(0.0, audio_in_seconds) * LIVE_AUDIO_IN_PER_MINUTE
            + max(0.0, audio_out_seconds) * LIVE_AUDIO_OUT_PER_MINUTE) / 60


def speech_cost(seconds: float) -> float:
    return max(0.0, seconds) * AZURE_SPEECH_PER_HOUR / 3600


def tts_cost(characters: int) -> float:
    return max(0, characters) * AZURE_TTS_PER_MILLION_CHARACTERS / 1_000_000


class DailyBudget:
    def __init__(self, *, cap_usd: float, redis=None, today=lambda: datetime.now(UTC).date()):
        self.cap_usd, self.redis, self.today = cap_usd, redis, today
        self._local: dict[str, int] = {}
        self._lock = threading.Lock()

    def _key(self) -> str:
        return f"ai:spend:{self.today().isoformat()}"

    def spent(self) -> float:
        key = self._key()
        if self.redis is not None:
            try:
                return int(self.redis.get(key) or 0) / MICRO
            except Exception as exc:
                logger.warning("ai budget read failed; this process counts alone error=%s", type(exc).__name__)
        with self._lock:
            return self._local.get(key, 0) / MICRO

    def allows(self) -> bool:
        """False once today's spend reached the cap; a cap of 0 turns the guard off."""
        return self.cap_usd <= 0 or self.spent() < self.cap_usd

    def charge(self, usd: float) -> None:
        amount = round(max(0.0, usd) * MICRO)
        if amount <= 0:
            return
        key = self._key()
        if self.redis is not None:
            try:
                self.redis.incrby(key, amount)
                self.redis.expire(key, 3 * 24 * 3600)
                return
            except Exception as exc:
                logger.warning("ai budget write failed; this process counts alone error=%s", type(exc).__name__)
        with self._lock:
            self._local[key] = self._local.get(key, 0) + amount


@lru_cache(maxsize=1)
def daily_budget() -> DailyBudget:
    from app.platform.config import settings
    redis = None
    if settings.REDIS_URL:
        try:
            import redis as redis_lib
            redis = redis_lib.Redis.from_url(settings.REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.5)
        except Exception as exc:
            logger.warning("ai budget redis unavailable error=%s", type(exc).__name__)
    return DailyBudget(cap_usd=settings.AI_DAILY_BUDGET_USD, redis=redis)
