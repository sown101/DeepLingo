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


class BoundaryRefused(RuntimeError):
    """The provider boundary's own budget would be exceeded by the next attempt: refused before anything was forwarded."""


class ProviderBudget:
    """The provider boundary's own budget, independent of the ledger under test. Each attempt is counted BEFORE it is
    forwarded, at a conservative per-attempt cost. A count is never decremented: an attempt whose outcome is not clear
    keeps its cost, and no reservation is refunded on this side. Any error while counting means nothing is forwarded."""

    def __init__(self, *, max_attempts: int, per_attempt_usd: float, max_usd: float):
        self.max_attempts, self.per_attempt_usd, self.max_usd = max_attempts, per_attempt_usd, max_usd
        self.attempts = 0

    def admit(self) -> None:
        if self.attempts + 1 > self.max_attempts:
            raise BoundaryRefused(f"the provider boundary allows {self.max_attempts} attempts; the next one is refused")
        if (self.attempts + 1) * self.per_attempt_usd > self.max_usd + 1e-12:
            raise BoundaryRefused(f"the provider boundary's USD budget of {self.max_usd} would be exceeded; the next attempt "
                                  "is refused")
        self.attempts += 1


class JournaledProviderTransport(httpx.BaseTransport):
    """The provider boundary: admits the attempt against its own budget, journals `provider_attempt` before forwarding the
    request, then the answer or the error. If the budget or the journal refuses the attempt, the request is never forwarded."""

    def __init__(self, inner: httpx.BaseTransport, journal: Journal, context: Callable[[], dict[str, Any]],
                 budget: ProviderBudget | None = None):
        self.inner, self.journal, self.context, self.budget = inner, journal, context, budget
        self.attempts = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.budget is not None:
            try:
                self.budget.admit()
            except BoundaryRefused as exc:
                self.journal.write("boundary_refused", url_host=request.url.host, reason=str(exc),
                                   attempts=self.budget.attempts, **self.context())
                raise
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
