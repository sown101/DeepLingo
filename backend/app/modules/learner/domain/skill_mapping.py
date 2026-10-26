"""Evidence -> learner skill contribution mapping (learner-owned pure policy)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from app.kernel.activity_types import ActivityType
from app.modules.content.contracts import ConceptType
from app.modules.learner.domain.models import MasteryDimension, SkillContribution, SkillType

if TYPE_CHECKING:
    # Type-only: assessment and learning sit above learner in the module DAG (ADR-015).
    from app.modules.assessment.contracts import Evidence
    from app.modules.content.contracts import Concept
    from app.modules.learning.contracts import SessionActivity


class SkillAggregationError(ValueError):
    pass


TEXT_BASED_ACTIVITIES = {
    ActivityType.MCQ,
    ActivityType.CLOZE,
    ActivityType.TRANSLATION,
    ActivityType.SENTENCE_BUILD,
    ActivityType.REVIEW,
}

ORAL_ACTIVITIES = {
    ActivityType.SPEAKING,
    ActivityType.SHADOWING,
    ActivityType.ROLEPLAY,
}


class EvidenceSkillMapper:
    def map(
        self,
        *,
        evidence: Evidence,
        activity: SessionActivity,
        concept: Concept,
        language_code: str,
    ) -> list[SkillContribution]:
        language = (language_code or "").strip().casefold()
        if not language:
            raise SkillAggregationError("Skill contribution requires a trusted language_code")

        skills = self._skills_for_evidence(evidence, activity, concept)
        return [
            SkillContribution(
                user_id=evidence.user_id,
                language_code=language,
                skill=skill,
                evidence_score=evidence.score,
                evidence_confidence=evidence.confidence,
                evidence_weight=evidence.weight,
                evidence_dimension=evidence.dimension,
                attempt_id=evidence.attempt_id,
                assessment_id=evidence.assessment_id,
                concept_id=evidence.concept_id,
                learning_object_id=evidence.learning_object_id,
                provenance=f"{evidence.provenance}:skill_mapper",
            )
            for skill in skills
        ]

    def _skills_for_evidence(
        self,
        evidence: Evidence,
        activity: SessionActivity,
        concept: Concept,
    ) -> list[SkillType]:
        dimension = evidence.dimension
        concept_type = concept.type.value if hasattr(concept.type, "value") else str(concept.type)

        if dimension == MasteryDimension.RECOGNITION:
            skills = [SkillType.VOCABULARY]
            if activity.activity_type in TEXT_BASED_ACTIVITIES:
                skills.append(SkillType.READING)
            return skills
        if dimension == MasteryDimension.COMPREHENSION:
            if activity.activity_type == ActivityType.DICTATION:
                return [SkillType.LISTENING]
            if activity.activity_type in TEXT_BASED_ACTIVITIES:
                return [SkillType.READING]
            return []
        if dimension == MasteryDimension.LISTENING:
            return [SkillType.LISTENING]
        if dimension == MasteryDimension.RECALL:
            if concept_type == ConceptType.GRAMMAR.value:
                return [SkillType.GRAMMAR]
            return [SkillType.VOCABULARY]
        if dimension == MasteryDimension.PRODUCTION:
            if activity.activity_type in ORAL_ACTIVITIES:
                return [SkillType.SPEAKING]
            if concept_type == ConceptType.GRAMMAR.value or activity.activity_type == ActivityType.SENTENCE_BUILD:
                return [SkillType.GRAMMAR]
            return []
        if dimension == MasteryDimension.SPEAKING:
            return [SkillType.SPEAKING]
        if dimension == MasteryDimension.PRONUNCIATION:
            return [SkillType.PRONUNCIATION]
        return []
