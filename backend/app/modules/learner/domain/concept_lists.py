"""The learner's "My words" (ADR-020).

A saved word is a learner request: it raises practice priority and nothing else. A known
word is written only by the database after a fully correct known check, never from client
input; it is left out of new practice.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ConceptList(str, Enum):
    SAVED = "saved"
    KNOWN = "known"


class SaveSource(str, Enum):
    LOOKUP = "lookup"
    MANUAL = "manual"
    OCCURRENCE = "occurrence"


class SavedWord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    concept_id: UUID
    save_source: SaveSource | None = None
    created_at: datetime | None = None


class KnownWord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    concept_id: UUID
    language_code: str
    created_at: datetime | None = None
