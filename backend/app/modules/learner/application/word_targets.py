"""Intentional learner targets, level warnings and the usage ladder.

All saved targets are immediately eligible for review.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Callable
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.content.contracts import Concept
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.ports import (
    LanguagePreferenceStore,
    ProfileStore,
    TargetEventStore,
    TargetStore,
)
from app.modules.learner.domain.ladder import EventKind, Outcome, TargetEvent, rung_from_events
from app.modules.learner.domain.levels import is_above_level, normalize_level
from app.modules.learner.domain.word_targets import TargetStatus, resolve_timezone

logger = logging.getLogger(__name__)


class WordTargetsError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str, extra: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.extra = extra or {}
        super().__init__(message)


class TargetSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declared_level: str | None = None


class TargetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: int = 0
    suspended: int = 0
    declared_level: str | None = None


class WordTargetsService:
    def __init__(self, *, targets: TargetStore, events: TargetEventStore,
                 preferences: LanguagePreferenceStore, profiles: ProfileStore,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.targets = targets
        self.events = events
        self.preferences = preferences
        self.profiles = profiles
        self.clock = clock

    # --- Settings and levels ---------------------------------------------------------------

    def settings(self, user_id: UUID, language_code: str) -> TargetSettings:
        preference = self.preferences.get_by_language_for_user(user_id=user_id, language_code=language_code)
        if preference is None:
            return TargetSettings()
        return TargetSettings(
            declared_level=normalize_level(language_code, getattr(preference, "declared_level", None)),
        )

    @staticmethod
    def level_of(concept: Concept) -> str | None:
        return normalize_level(concept.language_code, concept.difficulty_level)

    def check_level(self, user_id: UUID, concept: Concept, *, acknowledged: bool) -> None:
        """Warns, never blocks: an explicit add of a word more than one band above the learner's declared
        level needs one confirmation (`acknowledge_above_level`). Existing targets are never re-checked."""
        if acknowledged or self.targets.get(user_id, concept.id) is not None:
            return
        level = self.level_of(concept)
        declared = self.settings(user_id, concept.language_code).declared_level
        if is_above_level(concept.language_code, level, declared):
            raise WordTargetsError(
                "This word is above your level.", status_code=409, code="above_level",
                extra={"level": level, "declared_level": declared},
            )

    # --- Registering targets ---------------------------------------------------------------

    def register(self, user: CurrentUser, concept: Concept, *, save_source: str, explicit: bool, priority: int,
                 source_learning_object_id: UUID | None = None, acknowledge_above_level: bool = False) -> dict:
        if concept.id is None:
            raise WordTargetsError("This word cannot be saved right now.", status_code=503, code="word_unavailable")
        if explicit:
            self.check_level(user.id, concept, acknowledged=acknowledge_above_level)
        return self.targets.save(
            user.id, concept_id=concept.id, save_source=save_source, source_learning_object_id=source_learning_object_id,
            language_code=concept.language_code, level_label=self.level_of(concept), priority=priority,
            explicit=explicit,
        )

    def set_status(self, user: CurrentUser, concept_id: UUID, status: TargetStatus) -> dict:
        """Pause or resume a saved target."""
        row = self.targets.set_status(user.id, concept_id=concept_id, status=status.value, now=self.clock())
        if row is None:
            raise WordTargetsError("Word not found.", status_code=404, code="word_not_found")
        return row

    # --- Summary ---------------------------------------------------------------------------

    def summary(self, user_id: UUID, language_code: str, statuses: list[str]) -> TargetSummary:
        settings = self.settings(user_id, language_code)
        return TargetSummary(active=statuses.count(TargetStatus.ACTIVE),
                             suspended=statuses.count(TargetStatus.SUSPENDED), declared_level=settings.declared_level)

    # --- Events and the ladder -------------------------------------------------------------

    def _refresh_rung(self, user_id: UUID, concept_id: UUID) -> int | None:
        tz = resolve_timezone(self._timezone_name(user_id))
        for _ in range(3):
            target = self.targets.get(user_id, concept_id)
            if target is None:
                return None
            history = [
                TargetEvent(kind=EventKind(row["kind"]), outcome=Outcome(row["outcome"]),
                            occurred_at=_parse_time(row["occurred_at"]) or self.clock(),
                            context_key=row.get("context_key"))
                for row in self.events.list_for_concept(user_id, concept_id)
            ]
            rung = rung_from_events(history, tz)
            if self.targets.set_rung(user_id, saved_id=UUID(str(target["id"])), rung=rung,
                                     revision=target["rung_revision"]):
                return rung
        raise RuntimeError("Target evidence changed during rung refresh")

    def refresh_rung(self, user_id: UUID, concept_id: UUID, *, strict: bool = False) -> None:
        """Recompute the stored rung from review and speaking events. Strict mode lets speaking retry the projection."""
        try:
            self._refresh_rung(user_id, concept_id)
        except Exception:  # noqa: BLE001 - the answer and its event are already committed
            if strict:
                raise
            logger.warning("target rung not refreshed concept_id=%s", concept_id, exc_info=True)

    def _timezone_name(self, user_id: UUID) -> str | None:
        profile = self.profiles.get_by_user_id(user_id)
        return profile.timezone if profile is not None else None


def _parse_time(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
