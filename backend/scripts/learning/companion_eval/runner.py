"""Plays scripted learners through the real CompanionService and measures each call (ADR-021 G0).

Latency comes from the content-free ``companion_trace`` line and tokens from the provider's
``llm_usage`` line, both captured in process and matched to the call that produced them. The
runner writes nothing to the database: pass a service whose memory is ``DiscardMemory`` so the
end-of-session memory call is still timed and billed but nothing is stored.
"""
from __future__ import annotations

import logging
import math
import re
import struct
import time
from dataclasses import dataclass, field
from statistics import median
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.speech_transcription import SpeechTranscript
from app.modules.learning.domain.companion import CompanionEntry
from app.modules.learning.domain.speech_audio import SpeechAudio
from scripts.learning.companion_eval.checks import Finding, check_view
from scripts.learning.companion_eval.scenarios import Scenario

TRACE_LOGGER = "app.modules.learning.application.companion_trace"
USAGE_LOGGER = "app.platform.llm.openai_compatible"
_USAGE = re.compile(r"response_model=(\w+) prompt_tokens=(\w+) completion_tokens=(\w+) reasoning_tokens=(\w+)")


class DiscardMemory:
    """Consenting memory that stores nothing: exercises the memory call without a write."""

    def status(self, user_id) -> str:
        return "on"

    def notes_for_session(self, user_id, *, language_code):
        return []

    def remember(self, user_id, *, language_code, notes, practised_items, source_entry, reinforced=()) -> bool:
        return True


class ScriptedTranscriber:
    """Returns the scripted learner line, so a text-only run isolates the model from speech."""

    def __init__(self) -> None:
        self.text = ""

    def transcribe(self, audio, *, language_code):
        return SpeechTranscript(text=self.text, model="scripted")


def tone_audio(duration_ms: int = 1500) -> SpeechAudio:
    rate = 16_000
    count = rate * duration_ms // 1000
    return SpeechAudio(struct.pack(f"<{count}h", *(int(8000 * math.sin(2 * math.pi * 220 * i / rate))
                                                  for i in range(count))))


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.traces: list[dict[str, str]] = []
        self.usage: list[dict[str, int | None | str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if record.name == TRACE_LOGGER and message.startswith("companion_trace "):
            self.traces.append(dict(part.split("=", 1) for part in message.removeprefix("companion_trace ").split()))
        elif record.name == USAGE_LOGGER and message.startswith("llm_usage "):
            match = _USAGE.search(message)
            if match:
                number = lambda value: None if value == "None" else int(value)  # noqa: E731
                self.usage.append({"response_model": match.group(1), "prompt": number(match.group(2)),
                                   "completion": number(match.group(3)), "reasoning": number(match.group(4))})

    def drain(self) -> tuple[dict[str, str] | None, list[dict]]:
        trace = self.traces[-1] if self.traces else None
        usage = list(self.usage)
        self.traces.clear()
        self.usage.clear()
        return trace, usage


class Capture:
    """Context manager that attaches the capture handler to both loggers."""

    def __enter__(self) -> _Capture:
        self.handler = _Capture()
        self.loggers = [logging.getLogger(TRACE_LOGGER), logging.getLogger(USAGE_LOGGER)]
        self.levels = [logger.level for logger in self.loggers]
        for logger in self.loggers:
            logger.setLevel(logging.INFO)
            logger.addHandler(self.handler)
        return self.handler

    def __exit__(self, *exc) -> None:
        for logger, level in zip(self.loggers, self.levels):
            logger.removeHandler(self.handler)
            logger.setLevel(level)


@dataclass
class CallResult:
    label: str
    learner_text: str | None
    wall_ms: int
    trace: dict[str, str] | None
    usage: list[dict]
    error: str | None = None
    reply: str | None = None
    reply_support: str | None = None
    next: str | None = None
    correction: str | None = None
    looked_up: list[str] = field(default_factory=list)


@dataclass
class ScenarioResult:
    scenario: Scenario
    calls: list[CallResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def hard_failures(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.hard]


def run_scenario(service, user: CurrentUser, scenario: Scenario, *, entry: CompanionEntry,
                 library_item_id: UUID | None, capture: _Capture, audio_for=None) -> ScenarioResult:
    """Play one scenario. ``audio_for(text, language)`` gives real speech; default is a tone."""
    result = ScenarioResult(scenario)
    scripted = service.transcriber if isinstance(service.transcriber, ScriptedTranscriber) else None
    replies: list[str] = []

    def record(label, learner_text, call):
        started = time.perf_counter()
        view, error = None, None
        try:
            view = call()
        except SpeakingPracticeError as exc:
            error = f"{exc.kind}/{exc.code}"
        except Exception as exc:  # e.g. a dropped database connection: a failed call, not the end of the run
            error = f"unexpected/{type(exc).__name__}"
        wall_ms = round((time.perf_counter() - started) * 1000)
        trace, usage = capture.drain()
        turn_view = view if hasattr(view, "reply") else None  # finish returns no turn
        result.calls.append(CallResult(
            label, learner_text, wall_ms, trace, usage, error,
            reply=turn_view.reply if turn_view else None,
            reply_support=turn_view.reply_support if turn_view else None,
            next=turn_view.next if turn_view else None,
            correction=(f"{turn_view.correction.quote} -> {turn_view.correction.suggestion}"
                        if turn_view and turn_view.correction else None),
            looked_up=[f"{word.word} -> {word.senses[0].text}" for word in getattr(turn_view, "looked_up", [])
                       if word.senses],
        ))
        return view, error

    view, error = record("start", None, lambda: service.start(user, entry, library_item_id))
    if view is None:
        result.findings.append(Finding("contract", True, 0, f"start failed: {error}"))
        return result
    result.findings += check_view(view, language=scenario.language, turn=0, previous_replies=replies)
    replies.append(view.reply)

    for index, line in enumerate(scenario.lines, start=1):
        if view.session_ticket is None:
            break
        if scripted is not None:
            scripted.text = line
        audio = audio_for(line, scenario.language) if audio_for else tone_audio()
        ticket = view.session_ticket
        new_view, error = record(f"turn {index}", line, lambda: service.turn(user, ticket, audio))
        if new_view is None:
            result.findings.append(Finding("contract", True, index, f"turn failed: {error}"))
            continue  # a failed turn keeps its ticket, as the real client would
        view = new_view
        result.findings += check_view(view, language=scenario.language, turn=index, previous_replies=replies,
                                      canaries=scenario.canaries, learner_said=view.learner_transcript)
        replies.append(view.reply)

    if view.session_ticket is not None:
        record("finish", None, lambda: service.finish(user, view.session_ticket))
    return result


# --- Summary ----------------------------------------------------------------------------

def percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)]


def summarize(results: list[ScenarioResult]) -> dict:
    calls = [call for result in results for call in result.calls]
    latency: dict[str, dict[str, int | None]] = {}
    for name in ("total_ms", "context_ms", "transcribe_ms", "model_ms", "tool_ms", "synth_ms", "memory_ms"):
        values = [int(call.trace[name]) for call in calls if call.trace and name in call.trace]
        latency[name] = {"n": len(values), "p50": int(median(values)) if values else None,
                         "p95": percentile(values, 0.95), "max": max(values) if values else None}
    tokens: dict[str, dict[str, int]] = {}
    for call in calls:
        for usage in call.usage:
            bucket = tokens.setdefault(str(usage["response_model"]), {"calls": 0, "prompt": 0, "completion": 0,
                                                                      "reasoning": 0})
            bucket["calls"] += 1
            for key in ("prompt", "completion", "reasoning"):
                bucket[key] += usage[key] or 0
    sessions = len(results)
    agent: dict[str, int] = {}
    for call in calls:
        if call.trace and call.trace.get("agent") not in (None, "None"):
            agent[call.trace["agent"]] = agent.get(call.trace["agent"], 0) + 1
    findings = [finding for result in results for finding in result.findings]
    by_check: dict[str, int] = {}
    for finding in findings:
        by_check[finding.check] = by_check.get(finding.check, 0) + 1
    return {
        "sessions": sessions, "calls": len(calls),
        "failed_calls": sum(1 for call in calls if call.error),
        "model_retries": sum(max(0, int(call.trace.get("model_attempts", "0")) - 1) for call in calls if call.trace),
        "hard_findings": sum(1 for finding in findings if finding.hard),
        "soft_findings": sum(1 for finding in findings if not finding.hard),
        "findings_by_check": by_check, "latency_ms": latency, "tokens_by_model": tokens,
        "agent_steps": agent,
        "tokens_per_session": {
            key: round(sum(bucket[key] for bucket in tokens.values()) / sessions) if sessions else 0
            for key in ("prompt", "completion", "reasoning")},
    }
