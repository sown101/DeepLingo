"""Mastery summary: how the learner's Concepts are distributed over stored states.

Read-only projection of ConceptMastery as the backend MasteryUpdater stored it.
It introduces no thresholds: states are the persisted ``mastery_state`` values
and the strongest list ranks assessed Concepts by their stored ``overall``.
"""
from __future__ import annotations

from collections import Counter
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.ports import ConceptListReader, ConceptMasteryListReader
from app.modules.learner.domain.models import MasteryState

MAX_STRONGEST = 20
CONCEPT_BATCH = 150


class MasterySummaryError(ValueError):
    pass


class MasteryStateCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: MasteryState
    count: int


class StrongConcept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    text: str
    language_code: str
    overall: float = Field(ge=0, le=1)


class MasterySummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_concepts: int
    assessed_concepts: int
    by_state: list[MasteryStateCount]
    strongest: list[StrongConcept]


class MasterySummaryService:
    def __init__(self, *, concept_mastery: ConceptMasteryListReader, concepts: ConceptListReader):
        self.concept_mastery = concept_mastery
        self.concepts = concepts

    def summary(
        self,
        current_user: CurrentUser,
        *,
        strongest_limit: int,
        language_code: str | None = None,
    ) -> MasterySummaryView:
        if not 0 <= strongest_limit <= MAX_STRONGEST:
            raise MasterySummaryError("strongest_limit_out_of_range")
        rows = self.concept_mastery.list_for_user(user_id=current_user.id)
        concept_ids = [row.concept_id for row in rows]
        concepts = {}
        # Chunked so one learner with many Concepts never exceeds request limits.
        for start in range(0, len(concept_ids), CONCEPT_BATCH):
            for concept in self.concepts.list_by_ids(concept_ids[start:start + CONCEPT_BATCH]):
                concepts[concept.id] = concept
        if language_code is not None:
            rows = [row for row in rows if (concept := concepts.get(row.concept_id)) and concept.language_code == language_code]

        states = Counter(row.state for row in rows)
        assessed = sorted(
            (row for row in rows if row.sample_count > 0 and row.concept_id in concepts),
            key=lambda row: (-row.overall, str(row.concept_id)),
        )
        return MasterySummaryView(
            total_concepts=len(rows),
            assessed_concepts=sum(1 for row in rows if row.sample_count > 0),
            by_state=[MasteryStateCount(state=state, count=states[state]) for state in MasteryState if states[state]],
            strongest=[
                StrongConcept(
                    concept_id=row.concept_id,
                    text=concepts[row.concept_id].canonical_text,
                    language_code=concepts[row.concept_id].language_code,
                    overall=row.overall,
                )
                for row in assessed[:strongest_limit]
            ],
        )
