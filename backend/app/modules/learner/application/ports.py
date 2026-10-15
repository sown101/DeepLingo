"""Ports the learner module consumes (ADR-015).

Each Protocol lists only the methods learner calls. bootstrap/wiring/learner.py
passes the concrete repositories, which satisfy them structurally.
"""
from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.modules.content.contracts import Concept, Language, LearningObject
from app.modules.learner.domain.models import ConceptMastery, LearnerSkillState, Profile, UserLanguagePreference


# --- Learner-owned persistence ------------------------------------------------

class ProfileStore(Protocol):
    def get_by_user_id(self, user_id: UUID) -> Profile | None: ...

    def upsert_current_user(self, user_id: UUID, data: dict | None = None) -> Profile: ...


class LanguagePreferenceStore(Protocol):
    def list_for_user(self, user_id: UUID) -> list[UserLanguagePreference]: ...

    def get_for_user(self, preference_id: UUID, user_id: UUID) -> UserLanguagePreference | None: ...

    def get_by_language_for_user(self, *, user_id: UUID, language_code: str) -> UserLanguagePreference | None: ...

    def get_profile_for_user(self, user_id: UUID) -> UserLanguagePreference | None: ...

    def upsert_for_user(self, *, user_id: UUID, language_code: str, data: dict) -> UserLanguagePreference: ...

    def upsert_profile_for_user(
        self, *, user_id: UUID, learning_language: str, support_language: str,
    ) -> UserLanguagePreference: ...


class SkillStateStore(Protocol):
    def list_for_user(self, user_id: UUID, language_code: str | None = None) -> list[LearnerSkillState]: ...

    def get_for_user(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState | None: ...

    def upsert_initial(self, *, user_id: UUID, language_code: str, skill: str) -> LearnerSkillState: ...


class ConceptMasteryReader(Protocol):
    def get_for_user(self, *, user_id: UUID, concept_id: UUID) -> ConceptMastery | None: ...


# --- Content reads ------------------------------------------------------------

class ConceptMasteryListReader(Protocol):
    def list_for_user(self, *, user_id: UUID) -> list[ConceptMastery]: ...


class ConceptListReader(Protocol):
    def list_by_ids(self, concept_ids: list) -> list[Concept]: ...


class ConceptReader(Protocol):
    def get_by_id(self, concept_id) -> Concept | None: ...


class LearningObjectReader(Protocol):
    def get_by_id(self, learning_object_id: UUID) -> LearningObject | None: ...


class LanguageReader(Protocol):
    def get_active(self, code: str) -> Language | None: ...
