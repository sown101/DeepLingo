"""SEC-07: exception chains and messages are redacted before they reach log output."""
from __future__ import annotations

import io
import logging

import pytest
from pydantic import BaseModel, ValidationError

from app.platform import logging as platform_logging
from app.platform.logging import MAX_LOG_LINE_CHARS, RedactingFormatter, install_redaction, redact

SENTINEL = "learner-answer-sentinel-7f3a"
FAKE_GOOGLE_KEY = "AIza" + "A" * 35
FAKE_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"


class _Strict(BaseModel):
    score: int


class ProviderError(Exception):
    pass


def _capture(logger_name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RedactingFormatter(None, "%(levelname)s %(message)s"))
    logger = logging.getLogger(logger_name)
    logger.handlers = [handler]
    logger.propagate = False
    return logger, stream


def test_validation_input_in_a_chained_cause_is_redacted():
    logger, stream = _capture("sec07.validation")
    try:
        try:
            _Strict.model_validate({"score": SENTINEL})
        except ValidationError as exc:
            raise ProviderError("structured output rejected") from exc
    except ProviderError:
        logger.exception("assessment failed")

    output = stream.getvalue()
    assert SENTINEL not in output
    assert "input_value=<redacted>" in output
    assert "Traceback" in output and "structured output rejected" in output


def test_credentials_in_messages_and_provider_bodies_are_redacted():
    logger, stream = _capture("sec07.credentials")
    body = f'{{"error": "bad", "url": "https://x.test/v1?key={FAKE_GOOGLE_KEY}"}}'
    try:
        raise ProviderError(body)
    except ProviderError:
        logger.exception("call failed with Authorization: Bearer %s", FAKE_JWT)

    output = stream.getvalue()
    assert FAKE_GOOGLE_KEY not in output
    assert FAKE_JWT not in output
    assert "Bearer <redacted>" in output


def test_configured_secret_values_are_redacted(monkeypatch):
    monkeypatch.setattr(platform_logging, "_configured_secrets", lambda: ["service-role-value-123"])
    assert "service-role-value-123" not in redact("token=service-role-value-123 rejected")


def test_huge_single_line_bodies_are_truncated():
    line = "x" * (MAX_LOG_LINE_CHARS * 3)
    redacted = redact(line)
    assert len(redacted) < MAX_LOG_LINE_CHARS + 100
    assert "truncated" in redacted


def test_install_redaction_wraps_foreign_handlers_once():
    logger = logging.getLogger("sec07.celery")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.handlers = [handler]
    logger.propagate = False

    install_redaction(logger)
    install_redaction(logger)
    logger.error("token %s", FAKE_JWT)

    assert isinstance(handler.formatter, RedactingFormatter)
    assert not isinstance(handler.formatter._inner, RedactingFormatter)
    assert FAKE_JWT not in stream.getvalue()


@pytest.mark.parametrize("text", ["HTTP end GET /health -> 200 in 3.1ms", "Verifying Supabase JWT with mode=jwks"])
def test_ordinary_lines_pass_through_unchanged(text):
    assert redact(text) == text
