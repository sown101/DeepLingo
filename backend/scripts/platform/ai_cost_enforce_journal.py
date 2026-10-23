"""M2.3c enforce run: the journal, the harness's own request and USD caps, and the provider boundary that writes into it.

Everything here is independent of the ledger under test: the caps are counted by the harness. The provider boundary
journals an ATTEMPT before forwarding the request. That record proves the intent to send and that the journal accepted it;
it does NOT prove the request left the process, nor that the provider received it. Only the provider's answer or an
error recorded afterwards says what happened, and an attempt without either is an unknown outcome. A journal write that
fails stops the attempt (fail closed). The journal is a JSON Lines file outside the repository, fsynced per line.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import httpx


class JournalError(RuntimeError):
    """The journal could not record an event; the step it guards did not happen."""


class CapExceeded(SystemExit):
    """The run's own request or USD cap would be exceeded by the next request; nothing was sent."""


class Journal:
    def __init__(self, path: Path, run_id: str):
        self.path, self.run_id = path, run_id
        self._seq = len(self.read())

    def write(self, event: str, **fields: Any) -> dict[str, Any]:
        self._seq += 1
        record = {"run_id": self.run_id, "seq": self._seq, "event": event, **fields}
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise JournalError(f"journal write failed for {event}: {type(exc).__name__}") from exc
        return record

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Caps:
    """The run's ceilings, counted by the harness. `admit` counts an intent before it is journaled, so a request that
    could not be journaled still counts against the cap (conservative)."""

    def __init__(self, *, max_requests: int, max_usd: float):
        self.max_requests, self.max_usd = max_requests, max_usd
        self.requests = 0
        self.committed_usd = 0.0

    def admit(self, worst_usd: float) -> None:
        if self.requests + 1 > self.max_requests:
            raise CapExceeded(f"the run's request cap of {self.max_requests} would be exceeded; nothing was sent")
        if self.committed_usd + worst_usd > self.max_usd + 1e-12:
            raise CapExceeded(f"the run's USD cap of {self.max_usd} would be exceeded; nothing was sent")
        self.requests += 1
        self.committed_usd += worst_usd


class JournaledProviderTransport(httpx.BaseTransport):
    """The provider boundary: journals `provider_attempt` before forwarding the request, then the answer or the error.
    If the journal refuses the attempt, the request is never forwarded."""

    def __init__(self, inner: httpx.BaseTransport, journal: Journal, context: Callable[[], dict[str, Any]]):
        self.inner, self.journal, self.context = inner, journal, context
        self.attempts = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.journal.write("provider_attempt", url_host=request.url.host, **self.context())  # raises before forwarding
        self.attempts += 1
        try:
            response = self.inner.handle_request(request)
        except Exception as exc:
            self.journal.write("provider_error", error=type(exc).__name__, **self.context())
            raise
        usage = _usage_of(response)
        self.journal.write("provider_answer", status=response.status_code, usage=usage, **self.context())
        return response


def _usage_of(response: httpx.Response) -> dict[str, Any] | None:
    try:
        response.read()  # a live response is a stream until read; reading it here keeps the bytes for the caller
        body = response.json()
    except ValueError:
        return None
    usage = body.get("usage") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return None
    keys = ("prompt_tokens", "completion_tokens", "total_tokens")
    return {key: usage.get(key) for key in keys}


def atomic_write_text(path: Path, text: str) -> None:
    """Write a file so a reader sees the old or the new content, never a part. The temporary file is flushed and fsynced
    before the replace. The directory entry is fsynced where the platform allows it; on Windows it does not, so a power
    loss during the replace is NOT guaranteed to keep the new name. Nothing here claims more than that."""
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    try:
        directory = os.open(path.parent, os.O_RDONLY)
    except OSError:  # not available on this platform
        return
    try:
        os.fsync(directory)
    except OSError:
        pass
    finally:
        os.close(directory)
