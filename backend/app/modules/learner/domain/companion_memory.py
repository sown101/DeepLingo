"""Companion memory (ADR-018 phase 2): short structured notes about a consenting learner.

Memory is companion context only. No grading, Evidence, mastery, review or progression
rule reads it, and it never holds audio or full transcripts.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MemoryKind(str, Enum):
    INTEREST = "interest"
    RECURRING_ERROR = "recurring_error"
    PRACTISED_ITEM = "practised_item"
    PREFERENCE = "preference"
    SESSION_SUMMARY = "session_summary"


RETENTION = timedelta(days=180)
MAX_NOTES_PER_LANGUAGE = 200
MAX_TEXT_CHARS = 300
MAX_QUOTE_CHARS = 200


class CompanionMemoryNote(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID | None = None
    user_id: UUID
    language_code: str
    kind: MemoryKind
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    example_quote: str | None = Field(default=None, max_length=MAX_QUOTE_CHARS)
    concept_id: UUID | None = None
    usage_count: int = Field(default=1, ge=1)
    source_entry: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    expires_at: datetime | None = None


class CompanionMemorySetting(BaseModel):
    model_config = ConfigDict(extra="ignore")

    user_id: UUID
    memory_enabled: bool | None = None
    decided_at: datetime | None = None


def memory_status(setting: CompanionMemorySetting | None) -> str:
    """"ask" until the learner decides, then "on" or "off"."""
    if setting is None or setting.memory_enabled is None:
        return "ask"
    return "on" if setting.memory_enabled else "off"
