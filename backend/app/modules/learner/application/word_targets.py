"""The learner's targets (L1a): what is waiting, what is being learned today, and how far each word got.

New targets wait in the backlog. `activate_for_today` is the daily gate: it moves at most the learner's
daily limit of backlog targets to `active` per local day, highest priority first, and also queues the
words the learner looked up (so a lookup is never lost, but never floods review either). The ladder
rung of a target is a projection of its events; `record_event` stores an event and recomputes it.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Callable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.content.contracts import Concept
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.ports import (
    ConceptListReader,
    KnownIdsReader,
    LanguagePreferenceStore,
    LookedUpReader,
    ProfileStore,
    TargetEventStore,
    TargetStore,
)
from app.modules.learner.domain.ladder import EventKind, Outcome, TargetEvent, rung_from_events
from app.modules.learner.domain.levels import is_above_level, normalize_level
from app.modules.learner.domain.word_targets import (
    DEFAULT_DAILY_NEW_LIMIT,
    PRIORITY_LOOKUP,
    BacklogCandidate,
    TargetStatus,
    local_day_start,
    plan_activation,
    resolve_timezone,
    validate_daily_new_limit,
)

logger = logging.getLogger(__name__)

BACKLOG_SCAN = 500
LOOKUP_SCAN = 200


class WordTargetsError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str, extra: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.extra = extra or {}
        super().__init__(message)


class TargetSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declared_level: str | None = None
    daily_new_limit: int = DEFAULT_DAILY_NEW_LIMIT


class ActivationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activated: list[UUID] = Field(default_factory=list)
    remaining_backlog: int = 0


class TargetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backlog: int = 0
    active: int = 0
    suspended: int = 0
    known: int = 0
    activated_today: int = 0
    daily_new_limit: int = DEFAULT_DAILY_NEW_LIMIT
    declared_level: str | None = None


class WordTargetsService:
    def __init__(self, *, targets: TargetStore, events: TargetEventStore, known: KnownIdsReader,
                 concepts: ConceptListReader, preferences: LanguagePreferenceStore, profiles: ProfileStore,
                 looked_up: LookedUpReader | None = None, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.targets = targets
        self.events = events
        self.known = known
        self.concepts = concepts
        self.preferences = preferences
        self.profiles = profiles
        self.looked_up = looked_up
        self.clock = clock

    # --- Settings and levels ---------------------------------------------------------------

    def settings(self, user_id: UUID, language_code: str) -> TargetSettings:
        preference = self.preferences.get_by_language_for_user(user_id=user_id, language_code=language_code)
        if preference is None:
            return TargetSettings()
        return TargetSettings(
            declared_level=normalize_level(language_code, getattr(preference, "declared_level", None)),
            daily_new_limit=getattr(preference, "daily_new_limit", None) or DEFAULT_DAILY_NEW_LIMIT,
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
        """The learner's own choice: learn it now (beyond the daily gate), pause it, or send it back."""
        if self.known.concept_ids_for(user.id, [concept_id]):
            raise WordTargetsError("This word is already known.", status_code=409, code="word_known")
        row = self.targets.set_status(user.id, concept_id=concept_id, status=status.value, now=self.clock())
        if row is None:
            raise WordTargetsError("Word not found.", status_code=404, code="word_not_found")
        return row

    # --- The daily gate --------------------------------------------------------------------

    def activate_for_today(self, user: CurrentUser, language_code: str) -> ActivationResult:
        language = language_code.strip().casefold()
        self._queue_lookups(user.id, language)
        settings = self.settings(user.id, language)
        now = self.clock()
        since = local_day_start(now, self._timezone_name(user.id))
        activated_today = self.targets.count_activated_since(user.id, language_code=language, since=since)
        rows = self.targets.list_backlog(user.id, language_code=language, limit=BACKLOG_SCAN)
        known = self.known.concept_ids_for(user.id, [UUID(str(row["concept_id"])) for row in rows])
        candidates = [
            BacklogCandidate(concept_id=UUID(str(row["concept_id"])), priority=int(row.get("priority") or 0),
                             created_at=_parse_time(row.get("created_at")))
            for row in rows if UUID(str(row["concept_id"])) not in known
        ]
        activated: list[UUID] = []
        for item in plan_activation(candidates, activated_today=activated_today, daily_limit=settings.daily_new_limit):
            moved = self.targets.set_status(user.id, concept_id=item.concept_id, status=TargetStatus.ACTIVE.value,
                                            now=now, only_from=TargetStatus.BACKLOG.value)
            if moved is not None:
                activated.append(item.concept_id)
        return ActivationResult(activated=activated, remaining_backlog=len(candidates) - len(activated))

    def _queue_lookups(self, user_id: UUID, language: str) -> None:
        """Words looked up while watching become backlog targets (priority below an explicit save)."""
        if self.looked_up is None:
            return
        ids = list(dict.fromkeys(self.looked_up.concept_ids_for_user(user_id)))[:LOOKUP_SCAN]
        if not ids:
            return
        skip = self.targets.concept_ids_for(user_id, ids) | self.known.concept_ids_for(user_id, ids)
        fresh = [concept_id for concept_id in ids if concept_id not in skip]
        for concept in self.concepts.list_by_ids(fresh) if fresh else []:
            if concept.id is None or concept.language_code != language:
                continue
            self.targets.save(
                user_id, concept_id=concept.id, save_source="lookup", language_code=concept.language_code,
                level_label=self.level_of(concept), priority=PRIORITY_LOOKUP, explicit=False,
            )

    # --- Summary ---------------------------------------------------------------------------

    def summary(self, user_id: UUID, language_code: str, statuses: list[str], known_count: int) -> TargetSummary:
        settings = self.settings(user_id, language_code)
        since = local_day_start(self.clock(), self._timezone_name(user_id))
        counts = {status.value: 0 for status in TargetStatus}
        for status in statuses:
            counts[status] = counts.get(status, 0) + 1
        return TargetSummary(
            backlog=counts["backlog"], active=counts["active"], suspended=counts["suspended"], known=known_count,
            activated_today=self.targets.count_activated_since(user_id, language_code=language_code, since=since),
            daily_new_limit=settings.daily_new_limit, declared_level=settings.declared_level,
        )

    # --- Events and the ladder -------------------------------------------------------------

    def record_event(self, user_id: UUID, concept_id: UUID, *, kind: EventKind, outcome: Outcome, event_key: str,
                     occurred_at: datetime | None = None, context_key: str | None = None, quote: str | None = None,
                     error_type: str | None = None, judge: dict | None = None) -> int | None:
        """Stores one event (idempotent by key) and refreshes the stored rung; returns the rung, or None when
        the Concept is not one of the learner's targets (the event is still kept)."""
        when = occurred_at or self.clock()
        self.events.record(user_id, concept_id=concept_id, kind=kind.value, outcome=outcome.value, event_key=event_key,
                           occurred_at=when, context_key=context_key, quote=quote, error_type=error_type, judge=judge)
        return self._refresh_rung(user_id, concept_id)

    def _refresh_rung(self, user_id: UUID, concept_id: UUID) -> int | None:
        if self.targets.get(user_id, concept_id) is None:
            return None
        tz = resolve_timezone(self._timezone_name(user_id))
        history = [
            TargetEvent(kind=EventKind(row["kind"]), outcome=Outcome(row["outcome"]),
                        occurred_at=_parse_time(row["occurred_at"]) or self.clock(), context_key=row.get("context_key"))
            for row in self.events.list_for_concept(user_id, concept_id)
        ]
        rung = rung_from_events(history, tz)
        self.targets.set_rung(user_id, concept_id=concept_id, rung=rung)
        return rung

    def refresh_rung(self, user_id: UUID, concept_id: UUID, *, strict: bool = False) -> None:
        """Recomputes the stored rung from the Concept's events (the Quick review `recognition` event was stored
        with the graded answer). Defaults to best effort; strict mode lets L2 retry only the projection."""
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
