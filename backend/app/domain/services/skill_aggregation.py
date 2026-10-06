from uuid import UUID

from app.domain.models.knowledge import Concept, ConceptType
from app.domain.models.learner import ActivityType, Evidence, SessionActivity
from app.modules.learner.contracts import (
    LearnerSkillState,
    MasteryDimension,
    SkillContribution,
    SkillType,
)
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository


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


class SkillAggregator:
    def __init__(self, repository: LearnerSkillStateRepository):
        self.repository = repository

    def apply(self, contribution: SkillContribution) -> LearnerSkillState:
        current = self.repository.get_for_user(
            user_id=contribution.user_id,
            language_code=contribution.language_code,
            skill=contribution.skill.value,
        )
        base = _empty_skill_state(contribution) if current is None else current.model_dump()
        old_score = float(base["score"])
        old_sample_count = int(base["sample_count"])
        old_weight = max(old_sample_count, 1)
        new_score = _bounded(
            (
                old_score * old_weight
                + contribution.evidence_score * contribution.evidence_weight
            )
            / (old_weight + contribution.evidence_weight)
        )
        base["score"] = new_score
        base["sample_count"] = old_sample_count + 1
        base["confidence"] = _bounded(
            float(base["confidence"])
            + (1 - float(base["confidence"])) * 0.15 * contribution.evidence_confidence
        )
        base["version"] = int(base.get("version", 0)) if current is None else int(base.get("version", 0)) + 1
        return self.repository.upsert_state(_serialize_skill_state(base))


def _empty_skill_state(contribution: SkillContribution) -> dict:
    return {
        "user_id": contribution.user_id,
        "language_code": contribution.language_code,
        "skill": contribution.skill,
        "score": 0,
        "confidence": 0,
        "sample_count": 0,
        "version": 0,
    }


def _serialize_skill_state(data: dict) -> dict:
    payload = dict(data)
    payload.pop("updated_at", None)
    payload["user_id"] = str(payload["user_id"])
    if isinstance(payload["skill"], SkillType):
        payload["skill"] = payload["skill"].value
    return payload


def _bounded(value: float) -> float:
    return round(min(max(value, 0), 1), 3)
