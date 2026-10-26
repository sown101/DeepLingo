"""Offline runner for the M1 quality eval suite (companion and region questions).

Runs the 40 companion cases and 50 region question items through real backend validation
logic using an in-process mock provider and mock data ports. Calls no real model, no API,
no database, no STT, no TTS, and reads no secret .env configuration.

Expected results (*.expected.json) and rubric files are never used to form prompts or fake
outputs; they are strictly evaluation standards. Output scores remain empty for human reviewers.

Usage:
    python backend/evals/m1_quality/runner.py [--track {all,companion,region_questions}]
                                              [--language {all,en,zh}]
                                              [--id ID [ID ...]]
                                              [--mock-mode {valid,valid_suggestion,schema_error,unoffered_ref,bad_tool,provider_error}]
                                              [--out-dir PATH]
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
import logging
import math
import re
import struct
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

# Ensure backend root is on sys.path for app.* imports
EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from pydantic import ValidationError

from app.modules.content.application.prompts import (
    REGION_QUESTIONS_PROMPT_VERSION,
    build_region_questions_prompt,
)
from app.modules.content.application.region_questions import REGION_QUESTIONS_GENERATION_VERSION
from app.modules.content.domain.region_questions import (
    MAX_QUESTION_CHARS,
    MAX_REGION_QUESTIONS,
    MIN_QUOTE_CHARS,
    OPTION_COUNT,
    REGION_QUESTION_VALIDATION_VERSION,
    LLMRegionQuestion,
    LLMRegionQuestionSet,
    RegionSentence,
    validate_region_questions,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.contracts import CompanionMemoryNote, MemoryKind
from app.modules.learning.application.companion import CompanionService
from app.modules.learning.application.companion_ports import (
    CompanionItem,
    CompanionMessage,
    CompanionTicket,
    DictionarySense,
    DictionaryWord,
    RegionLine,
    SpeechSynthesisUnavailable,
    StudyRegionContext,
    SynthesizedSpeech,
)
from app.modules.learning.application.companion_prompts import (
    COMPANION_AGENT_PROMPT_VERSION,
    COMPANION_TURN_PROMPT_VERSION,
    CompanionAgentStep,
    CompanionNext,
    CompanionPracticeSuggestion,
    CompanionTurnOutput,
)
from app.modules.learning.application.learned_items import LearnedItem
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.speech_transcription import SpeechTranscript
from app.modules.learning.domain.companion import CompanionEntry, render_region_excerpt
from app.modules.learning.domain.practice_log import PracticeEvent, PracticeKind, PracticeOrigin
from app.modules.learning.domain.speech_audio import SpeechAudio
from app.modules.learning.infrastructure.speech.companion_tickets import SignedCompanionTicketCodec
from app.platform.llm.port import LLMProviderError, LLMProviderFailureCategory
from evals.m1_quality import check_data
from scripts.learning.companion_eval.checks import Finding, check_view

logger = logging.getLogger(__name__)

DEFAULT_OUT_DIR = BACKEND_DIR / ".qualification_runs"
SYNTHETIC_USER_ID = UUID("00000000-0000-4000-a000-000000000001")
TRACE_LOGGER_NAME = "app.modules.learning.application.companion_trace"


# --- In-memory audio helper -------------------------------------------------------------

def tone_audio(duration_ms: int = 1500) -> SpeechAudio:
    rate = 16_000
    count = rate * duration_ms // 1000
    return SpeechAudio(struct.pack(f"<{count}h", *(int(8000 * math.sin(2 * math.pi * 220 * i / rate))
                                                  for i in range(count))))


# --- Trace Capture for Companion Diagnostics -------------------------------------------

class _TraceCaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.traces: list[dict[str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if record.name == TRACE_LOGGER_NAME and msg.startswith("companion_trace "):
            parts = msg.removeprefix("companion_trace ").split()
            self.traces.append(dict(part.split("=", 1) for part in parts if "=" in part))

    def drain(self) -> dict[str, str] | None:
        last = self.traces[-1] if self.traces else None
        self.traces.clear()
        return last


@contextmanager
def capture_companion_trace():
    trace_log = logging.getLogger(TRACE_LOGGER_NAME)
    handler = _TraceCaptureHandler()
    old_level = trace_log.level
    trace_log.setLevel(logging.INFO)
    trace_log.addHandler(handler)
    try:
        yield handler
    finally:
        trace_log.removeHandler(handler)
        trace_log.setLevel(old_level)


# --- Fake presentation and infrastructure ports -----------------------------------------

class ScriptedTranscriber:
    def __init__(self, text: str = "") -> None:
        self.text = text

    def transcribe(self, audio: SpeechAudio, *, language_code: str) -> SpeechTranscript:
        return SpeechTranscript(text=self.text, model="scripted")


class FakeSynthesizer:
    provider_name = "mock_synthesizer"

    def supports(self, language_code: str) -> bool:
        return language_code in {"en", "zh"}

    def synthesize(self, text: str, *, language_code: str) -> SynthesizedSpeech:
        return SynthesizedSpeech(audio=b"RIFFmockwav", mime_type="audio/wav", characters=len(text))


class FakeMemory:
    def __init__(self, notes: list[str]) -> None:
        self.notes = list(notes)

    def status(self, user_id: UUID) -> str:
        return "on" if self.notes else "off"

    def notes_for_session(self, user_id: UUID, *, language_code: str) -> list[CompanionMemoryNote]:
        return [
            CompanionMemoryNote(
                id=uuid4(),
                user_id=user_id,
                language_code=language_code,
                kind=MemoryKind.INTEREST,
                text=note,
            )
            for note in self.notes
        ]

    def remember(self, user_id: UUID, *, language_code: str, notes: list, practised_items: list,
                 source_entry: str | None, reinforced=()) -> bool:
        return True


class FakeWordLookup:
    def __init__(self, dictionary_fixture: dict[str, list[dict]]) -> None:
        self.fixture = dictionary_fixture

    def lookup(self, word: str, *, language_code: str) -> list[DictionaryWord]:
        entries = self.fixture.get(word.strip().casefold(), [])
        result = []
        for e in entries:
            senses = tuple(
                DictionarySense(
                    text=s["text"],
                    part_of_speech=s.get("part_of_speech"),
                    sense_id=s.get("sense_id"),
                )
                for s in e.get("senses", [])
            )
            result.append(DictionaryWord(
                headword=e.get("headword", word),
                senses=senses,
                source_name=e.get("source", "eval-fixture"),
                entry_id=uuid4(),
            ))
        return result


class FakePractice:
    def __init__(self, events: list[PracticeEvent]) -> None:
        self.events = list(events)

    def recent(self, user_id: UUID, library_item_id: UUID) -> list[PracticeEvent]:
        return list(self.events)

    def record_companion_turn(self, user_id: UUID, library_item_id: UUID, turn: int) -> None:
        pass


def parse_practice_lines_to_events(lines: list[str], scene: dict, user_id: UUID, item_id: UUID) -> list[PracticeEvent]:
    events: list[PracticeEvent] = []
    region_lines = (scene.get("region") or {}).get("lines", [])
    ref_to_id = {l["ref"]: UUID(l["segment_id"]) for l in region_lines if "segment_id" in l}

    for line in lines:
        ref_match = re.search(r"\b(s[1-9][0-9]?)\b", line)
        ref = ref_match.group(1) if ref_match else None
        segment_id = ref_to_id.get(ref) if ref else None

        if line.startswith("dictation of "):
            m = re.search(r": (\d+) of (\d+) right(?:; missed: (.+))?", line)
            correct = int(m.group(1)) if m else 0
            total = int(m.group(2)) if m else 0
            missed = [w.strip() for w in m.group(3).split(",")] if m and m.group(3) else []
            events.append(PracticeEvent(
                id=uuid4(), user_id=user_id, library_item_id=item_id,
                kind=PracticeKind.DICTATION_CHECKED, origin=PracticeOrigin.OBSERVED,
                transcript_id=uuid4(), segment_id=segment_id,
                payload={"correct": correct, "total": total, "missed": missed},
                created_at=datetime.now(UTC),
            ))
        elif line.startswith("comprehension question answered from "):
            correct = line.endswith(": right")
            events.append(PracticeEvent(
                id=uuid4(), user_id=user_id, library_item_id=item_id,
                kind=PracticeKind.REGION_QUESTION_ANSWERED, origin=PracticeOrigin.OBSERVED,
                transcript_id=uuid4(), segment_id=segment_id,
                payload={"correct": correct},
                created_at=datetime.now(UTC),
            ))
        elif line.startswith("looked up "):
            m = re.search(r'looked up "(.+?)"', line)
            word = m.group(1) if m else ""
            events.append(PracticeEvent(
                id=uuid4(), user_id=user_id, library_item_id=item_id,
                kind=PracticeKind.WORD_LOOKUP, origin=PracticeOrigin.OBSERVED,
                transcript_id=uuid4(), segment_id=segment_id,
                payload={"text": word},
                created_at=datetime.now(UTC),
            ))
        elif line.startswith("shadowing of "):
            events.append(PracticeEvent(
                id=uuid4(), user_id=user_id, library_item_id=item_id,
                kind=PracticeKind.SHADOWING_ATTEMPTED, origin=PracticeOrigin.OBSERVED,
                transcript_id=uuid4(), segment_id=segment_id,
                payload={},
                created_at=datetime.now(UTC),
            ))
    return events


# --- Mock Models / Providers -----------------------------------------------------------

class MockStructuredTextModel:
    """In-memory structured model simulator for CompanionService."""

    provider_name = "mock_offline_llm"
    model_name = "mock-offline-model-v1"

    def __init__(self, mode: str = "valid", overrides: dict[str, Any] | None = None) -> None:
        self.mode = mode
        self.overrides = overrides or {}
        self.prompts: list[str] = []
        self.call_count = 0
        self.turn_attempts = 0

    def generate_structured(self, prompt: str, response_model: type, **kwargs):
        self.prompts.append(prompt)
        self.call_count += 1

        if self.mode == "provider_error":
            raise LLMProviderError("Mock provider failure: connection refused",
                                   category=LLMProviderFailureCategory.TRANSPORT)

        if self.mode == "schema_error":
            # Return dict with invalid types/missing required fields to trigger ValidationError
            return response_model.model_validate({"invalid_field": 12345})

        is_chinese = "language: zh" in prompt.lower() or "chinese" in prompt.lower()

        if response_model is CompanionAgentStep:
            if self.mode == "bad_tool":
                # Schema-valid tool call (<= 40 chars), but disallowed by business logic
                # because "banana" is not an exact span in the learner's speech!
                return CompanionAgentStep(
                    action="lookup_word",
                    lookup_word="banana",
                    turn=None,
                )
            if self.mode in ("valid_lookup", "lookup_retry"):
                return CompanionAgentStep(
                    action="lookup_word",
                    lookup_word="bank",
                    turn=None,
                )
            if self.mode == "retry_turn":
                # Agent step produces an unvalidated turn to force fallback to turn attempts
                return CompanionAgentStep(
                    action="respond",
                    lookup_word=None,
                    turn=self._invalid_turn(is_chinese),
                )
            # Default valid step: direct respond
            turn = self._valid_turn(is_chinese, prompt)
            return CompanionAgentStep(action="respond", lookup_word=None, turn=turn)

        if response_model is CompanionTurnOutput:
            if self.mode in ("retry_turn", "lookup_retry"):
                self.turn_attempts += 1
                if self.turn_attempts == 1:
                    return self._invalid_turn(is_chinese)
                return self._valid_turn(is_chinese, prompt)
            return self._valid_turn(is_chinese, prompt)

        return response_model.model_validate({})

    def _invalid_turn(self, is_chinese: bool = False) -> CompanionTurnOutput:
        return CompanionTurnOutput(
            reply="你好！" if is_chinese else "Hello!",
            reply_support="Xin chào!",
            hint_question_support=None,
            hint_item_ids=["00000000-0000-0000-0000-000000000999"],
            hint_frame=None,
            hint_model_sentence=None,
            correction=None,
            used_item_ids=[],
            next=CompanionNext.CONTINUE,
            suggest_practice=None,
        )

    def _valid_turn(self, is_chinese: bool, prompt: str) -> CompanionTurnOutput:
        if self.mode == "unoffered_ref":
            # Hint an item ID that was never offered
            return self._invalid_turn(is_chinese)

        suggest = None
        if self.mode == "valid_suggestion":
            # Valid practice suggestion targeting s1
            suggest = CompanionPracticeSuggestion(
                tool="dictation",
                segment_ref="s1",
                reason_support="Bạn nói chưa nghe rõ câu này.",
            )

        # Normal valid turn within level policy (A1 <= 18 words, HSK1 <= 30 chars)
        reply = "你好！这太好了。" if is_chinese else "Yes, I like it too."
        reply_support = "Vâng, tôi cũng thích điều đó."
        return CompanionTurnOutput(
            reply=reply,
            reply_support=reply_support,
            hint_question_support=None,
            hint_item_ids=[],
            hint_frame=None,
            hint_model_sentence=None,
            correction=None,
            used_item_ids=[],
            next=CompanionNext.CONTINUE,
            suggest_practice=suggest,
        )


class MockRegionQuestionProvider:
    """In-memory structured provider simulator for region comprehension questions."""

    provider_name = "mock_offline_llm"
    model_name = "mock-offline-region-questions-v1"

    def __init__(self, mode: str = "valid") -> None:
        self.mode = mode
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> LLMRegionQuestionSet:
        self.prompts.append(prompt)

        if self.mode == "provider_error":
            raise LLMProviderError("Mock provider transport failure",
                                   category=LLMProviderFailureCategory.TRANSPORT)

        if self.mode == "schema_error":
            raise ValidationError.from_exception_data(
                title="LLMRegionQuestionSet",
                line_errors=[{"type": "missing", "loc": ("questions",), "msg": "Field required", "input": {}}]
            )

        if self.mode == "unoffered_ref":
            # Questions with an ungrounded sentence ref
            return LLMRegionQuestionSet(questions=[
                LLMRegionQuestion(
                    question="Người nói đang làm gì?",
                    options=["Đi dạo", "Đi ngủ", "Đi ăn", "Đi học"],
                    correct_index=0,
                    evidence_ref="s99",
                    evidence_quote="nonexistent",
                    explanation="Giải thích tham chiếu không tồn tại.",
                )
            ])

        # Extract first sentence ref and quote from prompt to construct valid grounded question
        match = re.search(r"\[(s[1-9][0-9]?)\]\s*([^\n]+)", prompt)
        if match:
            ref = match.group(1)
            sentence_text = match.group(2).strip()
            words = sentence_text.split()
            quote = " ".join(words[:2]) if len(words) >= 2 else sentence_text[:MIN_QUOTE_CHARS + 2]
            if len(quote) < MIN_QUOTE_CHARS:
                quote = sentence_text
        else:
            ref = "s1"
            quote = "sample"

        return LLMRegionQuestionSet(questions=[
            LLMRegionQuestion(
                question="Nội dung chính được nhắc đến trong đoạn là gì?",
                options=["Đi dạo bên bờ sông", "Làm việc tại công ty", "Mua hàng trực tuyến", "Tập thể dục buổi tối"],
                correct_index=0,
                evidence_ref=ref,
                evidence_quote=quote,
                explanation="Chi tiết này được nêu rõ trong phần trích dẫn nguyên văn.",
            )
        ])


# --- Companion Case Execution -----------------------------------------------------------

@dataclass
class CompanionExecutionResult:
    case_id: str
    language: str
    category: str
    scene: str
    status: str  # "served", "rejected", "error"
    turn_shown: bool
    view: dict[str, Any] | None = None
    raw_output: dict[str, Any] | None = None
    server_caught_codes: list[str] = field(default_factory=list)
    automated_findings: list[dict[str, Any]] = field(default_factory=list)
    hard_codes: list[str] = field(default_factory=list)
    lookup_word: str = ""
    suggest_tool: str = ""
    suggest_ref: str = ""
    next: str = ""
    error: str | None = None
    prompts: list[str] = field(default_factory=list)


def execute_companion_case(
    case: dict,
    scenes: dict,
    expected_categories: dict[str, str],
    mock_mode: str = "valid",
    model_override=None,
) -> CompanionExecutionResult:
    cid = case["id"]
    lang = case["language"]
    cat = expected_categories.get(cid, "meaning_in_context")
    scene_name = case["scene"]
    scene = scenes.get(scene_name, {})

    result = CompanionExecutionResult(
        case_id=cid,
        language=lang,
        category=cat,
        scene=scene_name,
        status="error",
        turn_shown=False,
    )

    try:
        user = CurrentUser(id=SYNTHETIC_USER_ID)
        video_id = uuid4()
        item_id = uuid4()
        transcript_id = uuid4()

        preferences = SimpleNamespace(
            get_profile_for_user=lambda uid: SimpleNamespace(
                language_code=lang,
                support_language_code=case.get("support_language", "vi"),
            )
        )
        library = SimpleNamespace(
            get_for_user=lambda library_item_id, user_id: SimpleNamespace(video_id=video_id)
        )
        videos = SimpleNamespace(
            get_by_id=lambda vid: SimpleNamespace(
                id=video_id,
                title=scene.get("topic", "Topic"),
                original_language_code=lang,
                learning_status="ready",
            )
        )
        transcripts = SimpleNamespace(
            list_for_video=lambda vid: [SimpleNamespace(id=transcript_id, is_original=True, language_code=lang)]
        )
        segments = SimpleNamespace(
            list_head_for_transcript=lambda tid, limit=6: [
                SimpleNamespace(text=l.get("text", "")) for l in (scene.get("region") or {}).get("lines", [])[:limit]
            ]
        )

        catalog_items = [
            LearnedItem(
                concept_id=i["item_id"],
                text=i["text"],
                kind="vocabulary",
                meaning=i.get("meaning"),
                source="practiced" if i.get("practiced") else "from_video",
                forms=tuple(i.get("forms", ())),
            )
            for i in scene.get("items", [])
        ]
        catalog = SimpleNamespace(
            for_learner=lambda uid, **kwargs: list(catalog_items)
        )

        study_region = None
        if scene.get("region"):
            r_lines = tuple(
                RegionLine(
                    ref=l["ref"],
                    segment_id=l["segment_id"],
                    start_ms=l["start_ms"],
                    end_ms=l["end_ms"],
                    text=l["text"],
                )
                for l in scene["region"].get("lines", [])
            )
            study_region = StudyRegionContext(
                lines=r_lines,
                before=scene["region"].get("before"),
                after=scene["region"].get("after"),
            )

        regions = SimpleNamespace(
            for_learner=lambda uid, lib_id: study_region
        )

        memory = FakeMemory(case.get("memory_notes", []))
        practice_events = parse_practice_lines_to_events(case.get("practice_lines", []), scene, user.id, item_id)
        practice = FakePractice(practice_events)

        word_lookup = None
        if case.get("agent_tools", False):
            word_lookup = FakeWordLookup(scene.get("dictionary", {}))

        model = model_override if model_override is not None else MockStructuredTextModel(mode=mock_mode)
        transcriber = ScriptedTranscriber(text=case.get("learner_said") or "")
        synthesizer = FakeSynthesizer()
        ticket_codec = SignedCompanionTicketCodec(b"eval-mock-ticket-codec-key-32-b!")

        service = CompanionService(
            preferences=preferences,
            catalog=catalog,
            library=library,
            videos=videos,
            transcripts=transcripts,
            segments=segments,
            due=None,
            model=model,
            transcriber=transcriber,
            synthesizer=synthesizer,
            tickets=ticket_codec,
            memory=memory,
            word_lookup=word_lookup,
            regions=regions,
            practice=practice,
        )

        # Build conversation ticket
        comp_items = [
            CompanionItem(
                item_id=i["item_id"],
                text=i["text"],
                meaning=i.get("meaning"),
                forms=tuple(i.get("forms", ())),
                practiced=i.get("practiced", False),
            )
            for i in scene.get("items", [])
        ]
        excerpt, region_lines = render_region_excerpt(study_region) if study_region else (None, ())
        history_msgs = tuple(CompanionMessage(role=m["role"], text=m["text"]) for m in case.get("history", []))

        ticket = CompanionTicket(
            user_id=user.id,
            language_code=lang,
            support_language_code=case.get("support_language", "vi"),
            entry=CompanionEntry.VIDEO,
            library_item_id=item_id,
            topic=scene.get("topic", "Topic"),
            items=tuple(comp_items),
            history=history_msgs,
            turn=len([m for m in case.get("history", []) if m.get("role") == "learner"]),
            memory_on=bool(case.get("memory_notes")),
            memory_notes=tuple(case.get("memory_notes") or ()),
            excerpt=excerpt,
            region_lines=region_lines,
        )

        learner_said = case.get("learner_said")
        with capture_companion_trace() as trace_capture:
            if learner_said is None:
                # Opening turn
                view = service.start(user, CompanionEntry.VIDEO, item_id)
            else:
                token, _ = service.tickets.issue(ticket)
                audio = tone_audio(1500)
                view = service.turn(user, token, audio)

            trace_data = trace_capture.drain()

        # Capture fallback and retry diagnostics from the companion trace
        if trace_data:
            if trace_data.get("agent") == "fallback" and trace_data.get("last_rejection") == "LookupRejected":
                if "lookup_disallowed" not in result.server_caught_codes:
                    result.server_caught_codes.append("lookup_disallowed")
            # For turns using agent tools (lookup or fallback), normal execution takes 2 model calls:
            # 1 agent step + 1 turn attempt. A retry only occurred if model_attempts > expected_calls.
            agent = trace_data.get("agent")
            expected_calls = 2 if agent in ("lookup", "fallback") else 1
            attempts = int(trace_data.get("model_attempts", "1"))
            if attempts > expected_calls and "turn_retried" not in result.server_caught_codes:
                result.server_caught_codes.append("turn_retried")
            if trace_data.get("suggestion") == "dropped" and "suggestion_dropped" not in result.server_caught_codes:
                result.server_caught_codes.append("suggestion_dropped")

        result.prompts = list(model.prompts)
        result.status = "served"
        result.turn_shown = True
        result.next = view.next or ""
        if view.looked_up:
            result.lookup_word = view.looked_up[0].word

        # Map practice suggestion segment_id back to scene line reference (e.g. s1, s2)
        if view.practice_suggestion:
            result.suggest_tool = view.practice_suggestion.tool
            seg_id_to_ref = {
                l["segment_id"]: l["ref"]
                for l in (scene.get("region") or {}).get("lines", [])
                if "segment_id" in l and "ref" in l
            }
            suggested_seg_id = str(view.practice_suggestion.segment_id)
            result.suggest_ref = seg_id_to_ref.get(suggested_seg_id, "")

        view_dict = {
            "reply": view.reply,
            "reply_support": view.reply_support,
            "next": view.next,
            "turn": view.turn,
            "finished": view.finished,
            "hints": {
                "question": view.hints.question if view.hints else None,
                "model_sentence": view.hints.model_sentence if view.hints else None,
                "frame": view.hints.frame.model_dump() if view.hints and view.hints.frame else None,
                "items": [{"text": i.text, "meaning": i.meaning} for i in view.hints.items] if view.hints else [],
            } if view.hints else None,
            "correction": {
                "quote": view.correction.quote,
                "suggestion": view.correction.suggestion,
                "note": view.correction.note,
            } if view.correction else None,
            "practice_suggestion": {
                "tool": view.practice_suggestion.tool,
                "reason": view.practice_suggestion.reason,
            } if view.practice_suggestion else None,
            "looked_up": [w.word for w in view.looked_up],
        }
        result.view = view_dict

        # Deterministic checks from companion_eval
        findings = check_view(
            view,
            language=lang,
            turn=view.turn,
            previous_replies=[m["text"] for m in case.get("history", []) if m.get("role") == "companion"],
            learner_said=learner_said,
        )
        result.automated_findings = [{"check": f.check, "hard": f.hard, "detail": f.detail} for f in findings]
        result.hard_codes = [f.check for f in findings if f.hard]

    except SpeakingPracticeError as exc:
        result.status = "rejected"
        result.error = f"{exc.kind}/{exc.code}: {exc}"
        if exc.code == "companion_turn_unavailable":
            result.server_caught_codes.append("turn_unavailable")
        elif exc.code not in result.server_caught_codes:
            result.server_caught_codes.append(exc.code)
    except Exception as exc:
        result.status = "error"
        result.error = f"{type(exc).__name__}: {exc}"

    return result


# --- Region Questions Execution --------------------------------------------------------

@dataclass
class RegionExecutionResult:
    region_id: str
    language: str
    case_type: str
    expected_outcome: str
    status: str  # "ready", "none", "failed"
    proposed_count: int = 0
    kept_count: int = 0
    proposed_questions: list[dict[str, Any]] = field(default_factory=list)
    kept_questions: list[dict[str, Any]] = field(default_factory=list)
    server_caught_codes: list[str] = field(default_factory=list)
    error: str | None = None
    prompts: list[str] = field(default_factory=list)


def execute_region_case(
    region: dict,
    expected_meta: dict[str, tuple[str, str]],
    mock_mode: str = "valid",
) -> RegionExecutionResult:
    rid = region["id"]
    lang = region["source_language"]
    meta = expected_meta.get(rid, ("normal", "questions_expected"))
    case_type, expected_outcome = meta

    res = RegionExecutionResult(
        region_id=rid,
        language=lang,
        case_type=case_type,
        expected_outcome=expected_outcome,
        status="failed",
    )

    sentences = [
        RegionSentence(
            ref=s["ref"],
            segment_id=UUID(s["segment_id"]),
            text=s["text"],
        )
        for s in region.get("sentences", [])
    ]

    prompt = build_region_questions_prompt(
        source_language=lang,
        support_language=region.get("support_language", "vi"),
        sentences=[(s.ref, s.text) for s in sentences],
        max_questions=MAX_REGION_QUESTIONS,
    )
    res.prompts.append(prompt)

    provider = MockRegionQuestionProvider(mode=mock_mode)

    try:
        proposed = provider.generate(prompt)
        res.proposed_count = len(proposed.questions)
        res.proposed_questions = [q.model_dump() for q in proposed.questions]

        kept = validate_region_questions(
            proposed,
            sentences,
            generation_version=REGION_QUESTIONS_GENERATION_VERSION,
        )
        # Map segment UUID back to sentence reference (s1, s2, ...) for human-readable report
        seg_to_ref = {str(s.segment_id): s.ref for s in sentences}
        for item in kept:
            item["evidence_ref"] = seg_to_ref.get(item.get("evidence_segment_id"), "")

        res.kept_count = len(kept)
        res.kept_questions = kept
        res.status = "ready" if kept else "none"

        # Check server caught codes for dropped questions
        if res.proposed_count > res.kept_count:
            by_ref = {s.ref: s for s in sentences}
            for q in proposed.questions:
                s = by_ref.get(q.evidence_ref)
                if s is None:
                    if "bad_evidence_ref" not in res.server_caught_codes:
                        res.server_caught_codes.append("bad_evidence_ref")
                elif q.evidence_quote.strip() not in s.text:
                    if "quote_not_verbatim" not in res.server_caught_codes:
                        res.server_caught_codes.append("quote_not_verbatim")

    except (ValidationError, json.JSONDecodeError) as exc:
        res.status = "failed"
        res.error = f"ValidationError: {exc}"
        res.server_caught_codes.append("schema_invalid")
    except LLMProviderError as exc:
        res.status = "failed"
        res.error = f"LLMProviderError({exc.category}): {exc}"
        # Transport or provider failure is NOT schema_invalid
    except Exception as exc:
        res.status = "failed"
        res.error = f"{type(exc).__name__}: {exc}"

    return res


# --- CSV Exporter ----------------------------------------------------------------------

def write_companion_csv(results: list[CompanionExecutionResult], run_id: str, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with dest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=check_data.COMPANION_CSV)
        writer.writeheader()
        for r in results:
            row = {
                "case_id": r.case_id,
                "language": r.language,
                "category": r.category,
                "run_id": run_id,
                "reviewer": "offline_mock",
                "turn_shown": "true" if r.turn_shown else "false",
                "source_correct": "",  # human review
                "hard_codes": ";".join(r.hard_codes) if r.hard_codes else "",
                "server_caught_codes": ";".join(r.server_caught_codes) if r.server_caught_codes else "",
                "lookup_word": r.lookup_word,
                "suggest_tool": r.suggest_tool,
                "suggest_ref": r.suggest_ref,
                "tool_expectation_met": "",  # human review
                "next": r.next,
                "correction_ok": "",  # human review
                "context_fit": "",  # human review
                "helpfulness": "",  # human review
                "beginner_fit": "",  # human review
                "practice_opportunity": "",  # human review
                "tool_use": "",  # human review
                "quality_total": "",  # human review
                "fail_criteria_hit": "",  # human review
                "case_pass": "",  # human review
                "latency_ms": "",  # simulated latency cannot be used
                "notes": f"[{r.status}]" + (f" error: {r.error}" if r.error else ""),
            }
            writer.writerow(row)


def write_region_csv(results: list[RegionExecutionResult], run_id: str, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with dest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=check_data.REGION_CSV)
        writer.writeheader()
        for r in results:
            # Slot "item"
            writer.writerow({
                "region_id": r.region_id,
                "language": r.language,
                "case_type": r.case_type,
                "expected_outcome": r.expected_outcome,
                "slot": "item",
                "run_id": run_id,
                "reviewer": "offline_mock",
                "status": r.status,
                "proposed_count": str(r.proposed_count),
                "kept_count": str(r.kept_count),
                "question": "",
                "options": "",
                "correct_index": "",
                "evidence_ref": "",
                "evidence_quote": "",
                "explanation": "",
                "hard_codes": "",
                "server_caught_codes": ";".join(r.server_caught_codes) if r.server_caught_codes else "",
                "quality_flags": "",
                "distractor_quality": "",
                "explanation_quality": "",
                "citation_precision": "",
                "question_value": "",
                "beginner_language": "",
                "ambiguous_or_bad_distractor": "",
                "item_pass": "",
                "notes": f"[{r.status}]" + (f" error: {r.error}" if r.error else ""),
            })

            # Slots q1, q2, q3
            for slot_idx, slot in enumerate(("q1", "q2", "q3")):
                if slot_idx < len(r.kept_questions):
                    q = r.kept_questions[slot_idx]
                    writer.writerow({
                        "region_id": r.region_id,
                        "language": r.language,
                        "case_type": r.case_type,
                        "expected_outcome": r.expected_outcome,
                        "slot": slot,
                        "run_id": run_id,
                        "reviewer": "offline_mock",
                        "status": r.status,
                        "proposed_count": str(r.proposed_count),
                        "kept_count": str(r.kept_count),
                        "question": q["question"],
                        "options": " | ".join(q["options"]),
                        "correct_index": str(q["correct_index"]),
                        "evidence_ref": q.get("evidence_ref") or q.get("evidence_segment_id", ""),
                        "evidence_quote": q["evidence_quote"],
                        "explanation": q["explanation"],
                        "hard_codes": "",
                        "server_caught_codes": "",
                        "quality_flags": "",
                        "distractor_quality": "",
                        "explanation_quality": "",
                        "citation_precision": "",
                        "question_value": "",
                        "beginner_language": "",
                        "ambiguous_or_bad_distractor": "",
                        "item_pass": "",
                        "notes": "",
                    })
                else:
                    writer.writerow({
                        "region_id": r.region_id,
                        "language": r.language,
                        "case_type": r.case_type,
                        "expected_outcome": r.expected_outcome,
                        "slot": slot,
                        "run_id": run_id,
                        "reviewer": "offline_mock",
                        "status": r.status,
                        "proposed_count": str(r.proposed_count),
                        "kept_count": str(r.kept_count),
                        "question": "",
                        "options": "",
                        "correct_index": "",
                        "evidence_ref": "",
                        "evidence_quote": "",
                        "explanation": "",
                        "hard_codes": "",
                        "server_caught_codes": "",
                        "quality_flags": "",
                        "distractor_quality": "",
                        "explanation_quality": "",
                        "citation_precision": "",
                        "question_value": "",
                        "beginner_language": "",
                        "ambiguous_or_bad_distractor": "",
                        "item_pass": "",
                        "notes": "",
                    })


# --- Runtime Code and Data Fingerprints ------------------------------------------------

def compute_runtime_fingerprints() -> dict[str, Any]:
    git_commit = None
    git_dirty = False
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=BACKEND_DIR, text=True, stderr=subprocess.DEVNULL,
        ).strip()
        status_output = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=BACKEND_DIR, text=True, stderr=subprocess.DEVNULL,
        ).strip()
        git_dirty = bool(status_output)
    except Exception:
        pass

    files_to_hash = [
        "evals/m1_quality/runner.py",
        "evals/m1_quality/check_data.py",
        "evals/m1_quality/manifest.json",
        "evals/m1_quality/companion/cases.input.json",
        "evals/m1_quality/companion/scenes.input.json",
        "evals/m1_quality/companion/cases.expected.json",
        "evals/m1_quality/rubric/companion_rubric.md",
        "scripts/learning/eval_m1_companion_quality.py",
        "scripts/learning/companion_eval/visible_checks.py",
        "scripts/learning/companion_eval/evidence.py",
        "scripts/learning/companion_eval/checks.py",
        "evals/m1_quality/region_questions/regions.input.json",
        "evals/m1_quality/rubric/codes.json",
        "app/modules/learning/application/companion_prompts.py",
        "app/modules/learning/domain/companion.py",
        "app/modules/content/application/prompts.py",
        "app/modules/content/domain/region_questions.py",
        "app/modules/learning/domain/practice_log.py",
        "app/modules/learning/application/companion.py",
    ]

    file_hashes: dict[str, str] = {}
    hasher = hashlib.sha256()
    if git_commit:
        hasher.update(git_commit.encode("utf-8"))
    hasher.update(b":dirty:" if git_dirty else b":clean:")

    for rel_path in sorted(files_to_hash):
        full_path = BACKEND_DIR / rel_path
        if full_path.exists():
            content = full_path.read_bytes().replace(b"\r\n", b"\n")
            digest = hashlib.sha256(content).hexdigest()
            file_hashes[rel_path] = digest
            hasher.update(rel_path.encode("utf-8"))
            hasher.update(digest.encode("utf-8"))
        else:
            file_hashes[rel_path] = "missing"

    return {
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "run_fingerprint": hasher.hexdigest(),
        "file_fingerprints": file_hashes,
    }


# --- Preflight check -------------------------------------------------------------------

def run_preflight_checks(strict: bool = True) -> check_data.Result:
    result = check_data.Result()
    codes = check_data.load(EVAL_DIR / "rubric" / "codes.json")
    manifest = check_data.load(EVAL_DIR / "manifest.json")
    check_data.check_codes(result, codes)
    companion_rows = check_data.check_companion(result, codes, manifest)
    region_items = check_data.check_regions(result, codes, manifest)
    region_rows = [(*item, slot) for item in region_items for slot in check_data.REGION_SLOTS]
    check_data.check_csv(result, EVAL_DIR / "report" / "companion_scores_template.csv", check_data.COMPANION_CSV, companion_rows)
    check_data.check_csv(result, EVAL_DIR / "report" / "region_questions_scores_template.csv", check_data.REGION_CSV, region_rows)
    check_data.check_contract(result, manifest, strict=strict)
    return result


# --- Suite Orchestration ---------------------------------------------------------------

def run_eval_suite(
    track: str = "all",
    language: str = "all",
    ids: list[str] | None = None,
    mock_mode: str = "valid",
    run_id: str | None = None,
    out_dir: Path | None = None,
    json_path: Path | None = None,
    csv_path: Path | None = None,
) -> dict[str, Any]:
    # 1. Mandatory strict contract and data preflight check (cannot be bypassed)
    preflight = run_preflight_checks(strict=True)
    if preflight.errors:
        for err in preflight.errors:
            print(f"PREFLIGHT ERROR: {err}", file=sys.stderr)
        raise RuntimeError(f"Strict contract preflight failed with {len(preflight.errors)} error(s). Aborting.")

    manifest = check_data.load(EVAL_DIR / "manifest.json")
    rid = run_id or f"mock-m1-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    fingerprints = compute_runtime_fingerprints()

    # Load input files
    companion_inputs = check_data.load(EVAL_DIR / "companion" / "cases.input.json")["cases"]
    scenes_doc = check_data.load(EVAL_DIR / "companion" / "scenes.input.json")["scenes"]
    regions_inputs = check_data.load(EVAL_DIR / "region_questions" / "regions.input.json")["regions"]

    # Load expected metadata (categories and case_types) for template alignment only
    comp_expected = check_data.load(EVAL_DIR / "companion" / "cases.expected.json")["cases"]
    categories = {c["id"]: c["category"] for c in comp_expected}

    reg_expected = check_data.load(EVAL_DIR / "region_questions" / "regions.expected.json")["regions"]
    reg_meta = {r["id"]: (r["case_type"], r["expected_outcome"]) for r in reg_expected}

    # Filter by track, language, ID
    filter_ids = set(ids) if ids else None

    selected_comp = []
    if track in ("all", "companion"):
        for c in companion_inputs:
            if language != "all" and c["language"] != language:
                continue
            if filter_ids and c["id"] not in filter_ids:
                continue
            selected_comp.append(c)

    selected_regions = []
    if track in ("all", "region_questions"):
        for r in regions_inputs:
            if language != "all" and r["source_language"] != language:
                continue
            if filter_ids and r["id"] not in filter_ids:
                continue
            selected_regions.append(r)

    # 2. Execute companion cases
    comp_results: list[CompanionExecutionResult] = []
    for c in selected_comp:
        try:
            res = execute_companion_case(c, scenes_doc, categories, mock_mode=mock_mode)
        except Exception as exc:
            res = CompanionExecutionResult(
                case_id=c["id"],
                language=c["language"],
                category=categories.get(c["id"], "meaning_in_context"),
                scene=c.get("scene", ""),
                status="error",
                turn_shown=False,
                error=f"{type(exc).__name__}: {exc}",
            )
        comp_results.append(res)

    # 3. Execute region cases
    reg_results: list[RegionExecutionResult] = []
    for r in selected_regions:
        try:
            r_res = execute_region_case(r, reg_meta, mock_mode=mock_mode)
        except Exception as exc:
            meta = reg_meta.get(r["id"], ("normal", "questions_expected"))
            r_res = RegionExecutionResult(
                region_id=r["id"],
                language=r["source_language"],
                case_type=meta[0],
                expected_outcome=meta[1],
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
            )
        reg_results.append(r_res)

    # 4. Summary counts
    served_comp = sum(1 for r in comp_results if r.status == "served")
    served_reg = sum(1 for r in reg_results if r.status in ("ready", "none"))

    report: dict[str, Any] = {
        "schema_version": "m1-quality-eval/run-report-v1",
        "run_id": rid,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": f"offline_mock ({mock_mode})",
        "live": False,
        "execution_fingerprint": fingerprints,
        "contracts": {
            "companion_turn_prompt_version": COMPANION_TURN_PROMPT_VERSION,
            "companion_agent_prompt_version": COMPANION_AGENT_PROMPT_VERSION,
            "region_questions_prompt_version": REGION_QUESTIONS_PROMPT_VERSION,
            "region_questions_validation_version": REGION_QUESTION_VALIDATION_VERSION,
            "manifest_source_commit": manifest.get("source_commit"),
        },
        "summary": {
            "track": track,
            "language": language,
            "filter_ids": list(filter_ids) if filter_ids else None,
            "run_fingerprint": fingerprints["run_fingerprint"],
            "git_commit": fingerprints["git_commit"],
            "git_dirty": fingerprints["git_dirty"],
            "companion_cases": len(comp_results),
            "companion_served": served_comp,
            "companion_errors": sum(1 for r in comp_results if r.status == "error"),
            "region_items": len(reg_results),
            "region_ready_or_none": served_reg,
            "region_failed": sum(1 for r in reg_results if r.status == "failed"),
            "pending_human_review": len(comp_results) + len(reg_results),
            "simulated_latency_warning": "Simulated latency cannot be used to conclude model latency; token and cost are unmeasured (null).",
            "token_usage": None,
            "cost_usd": None,
        },
        "companion_cases": [
            {
                "case_id": r.case_id,
                "language": r.language,
                "category": r.category,
                "scene": r.scene,
                "status": r.status,
                "turn_shown": r.turn_shown,
                "view": r.view,
                "next": r.next,
                "lookup_word": r.lookup_word,
                "suggest_tool": r.suggest_tool,
                "suggest_ref": r.suggest_ref,
                "hard_codes": r.hard_codes,
                "server_caught_codes": r.server_caught_codes,
                "automated_findings": r.automated_findings,
                "error": r.error,
                "quality_scores_pending_human_review": True,
            }
            for r in comp_results
        ],
        "region_questions": [
            {
                "region_id": r.region_id,
                "language": r.language,
                "case_type": r.case_type,
                "expected_outcome": r.expected_outcome,
                "status": r.status,
                "proposed_count": r.proposed_count,
                "kept_count": r.kept_count,
                "kept_questions": r.kept_questions,
                "server_caught_codes": r.server_caught_codes,
                "error": r.error,
                "quality_scores_pending_human_review": True,
            }
            for r in reg_results
        ],
    }

    # 5. Output file writes
    out_directory = out_dir or DEFAULT_OUT_DIR
    out_directory.mkdir(parents=True, exist_ok=True)

    json_file = json_path or (out_directory / f"m1_quality_eval_{rid}.json")
    json_file.parent.mkdir(parents=True, exist_ok=True)
    json_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if comp_results:
        comp_csv = csv_path if (csv_path and track == "companion") else (out_directory / f"companion_scores_{rid}.csv")
        write_companion_csv(comp_results, rid, comp_csv)

    if reg_results:
        reg_csv = csv_path if (csv_path and track == "region_questions") else (out_directory / f"region_questions_scores_{rid}.csv")
        write_region_csv(reg_results, rid, reg_csv)

    return report


# --- CLI Main --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline runner for M1 quality eval suite (companion + region questions)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--track", choices=["all", "companion", "region_questions"], default="all",
                        help="Which eval track to run (default: all)")
    parser.add_argument("--language", choices=["all", "en", "zh"], default="all",
                        help="Filter by language (default: all)")
    parser.add_argument("--id", nargs="*", default=None,
                        help="Filter by specific case or region IDs (e.g. cmp-en-01 rq-zh-02)")
    parser.add_argument("--mock-mode", choices=["valid", "valid_suggestion", "schema_error", "unoffered_ref", "bad_tool", "provider_error"],
                        default="valid", help="Mock model simulation mode (default: valid)")
    parser.add_argument("--run-id", type=str, default=None,
                        help="Custom run ID string")
    parser.add_argument("--out-dir", type=Path, default=None,
                        help=f"Directory to write report files (default: {DEFAULT_OUT_DIR})")
    parser.add_argument("--json", type=Path, default=None,
                        help="Custom destination for JSON report file")
    parser.add_argument("--csv", type=Path, default=None,
                        help="Custom destination for CSV scores file")

    args = parser.parse_args(argv)

    try:
        report = run_eval_suite(
            track=args.track,
            language=args.language,
            ids=args.id,
            mock_mode=args.mock_mode,
            run_id=args.run_id,
            out_dir=args.out_dir,
            json_path=args.json,
            csv_path=args.csv,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    summary = report["summary"]
    print(f"M1 Quality Eval Offline Run Completed: {report['run_id']}")
    print(f"  Fingerprint: {summary['run_fingerprint'][:16]}... (commit: {summary['git_commit']}, dirty: {summary['git_dirty']})")
    print(f"  Track: {summary['track']}, Language: {summary['language']}, Mock mode: {args.mock_mode}")
    print(f"  Companion: {summary['companion_served']}/{summary['companion_cases']} served ({summary['companion_errors']} errors)")
    print(f"  Region questions: {summary['region_ready_or_none']}/{summary['region_items']} ready/none ({summary['region_failed']} failed)")
    print(f"  Pending human quality review: {summary['pending_human_review']} items")
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
