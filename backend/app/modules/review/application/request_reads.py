"""Request-scoped read caches for review selection.

Candidate listing, eligibility and scoring each look up the same Concepts and
learner projections for every candidate. These wrappers batch the first lookup
and memoize the rest for the lifetime of one request; wiring builds a fresh
instance per request, so no state outlives it.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from app.modules.content.contracts import Concept
from app.modules.learner.contracts import ConceptMastery, LearnerSkillState
from app.modules.review.application.ports import (
    ConceptMasteryReader,
    ConceptReader,
    LearnerSkillStateReader,
)


class BatchConceptReader(ConceptReader, Protocol):
    def list_by_ids(self, concept_ids: list) -> list[Concept]: ...


class BatchConceptMasteryReader(ConceptMasteryReader, Protocol):
    def list_for_user_concepts(self, *, user_id: UUID, concept_ids: list[UUID]) -> list[ConceptMastery]: ...


@runtime_checkable
class ConceptPreloader(Protocol):
    def preload(self, concept_ids: list) -> None: ...


@runtime_checkable
class ConceptMasteryPreloader(Protocol):
    def preload(self, *, user_id: UUID, concept_ids: list[UUID]) -> None: ...


class CachedConceptReader:
    def __init__(self, inner: BatchConceptReader):
        self._inner = inner
        self._concepts: dict[str, Concept | None] = {}

    def preload(self, concept_ids: list) -> None:
        missing = list(dict.fromkeys(str(item) for item in concept_ids if str(item) not in self._concepts))
        if not missing:
            return
        found = {str(concept.id): concept for concept in self._inner.list_by_ids(missing)}
        for key in missing:
            self._concepts[key] = found.get(key)

    def get_by_id(self, concept_id) -> Concept | None:
        key = str(concept_id)
        if key not in self._concepts:
            self._concepts[key] = self._inner.get_by_id(concept_id)
        return self._concepts[key]


class CachedConceptMasteryReader:
    def __init__(self, inner: BatchConceptMasteryReader):
        self._inner = inner
        self._mastery: dict[tuple[str, str], ConceptMastery | None] = {}

    def preload(self, *, user_id: UUID, concept_ids: list[UUID]) -> None:
        missing = list(dict.fromkeys(
            str(item) for item in concept_ids if (str(user_id), str(item)) not in self._mastery
        ))
        if not missing:
            return
        rows = self._inner.list_for_user_concepts(user_id=user_id, concept_ids=[UUID(item) for item in missing])
        found = {str(row.concept_id): row for row in rows if str(row.user_id) == str(user_id)}
        for key in missing:
            self._mastery[(str(user_id), key)] = found.get(key)

    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None:
        key = (str(user_id), str(concept_id))
        if key not in self._mastery:
            self._mastery[key] = self._inner.get_for_user(user_id=user_id, concept_id=concept_id)
        return self._mastery[key]


class CachedLearnerSkillStateReader:
    def __init__(self, inner: LearnerSkillStateReader):
        self._inner = inner
        self._states: dict[tuple[str, str, str], LearnerSkillState | None] = {}

    def get_for_user(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState | None:
        key = (str(user_id), language_code, skill)
        if key not in self._states:
            self._states[key] = self._inner.get_for_user(user_id=user_id, language_code=language_code, skill=skill)
        return self._states[key]
