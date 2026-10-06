"""Learner-state target computation from accepted Evidence (learner-owned pure policy).

Assessment accepts Evidence and coordinates the atomic commit; the values written
for ConceptMastery and LearnerSkillState are computed here.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from app.modules.learner.domain.models import (
    ConceptMastery,
    LearnerSkillState,
    MasteryDimension,
    MasteryState,
    SkillContribution,
    SkillType,
)

if TYPE_CHECKING:
    # Type-only: assessment sits above learner in the module DAG (ADR-015).
    from app.modules.assessment.contracts import Evidence


class MasteryTargetError(ValueError):
    pass


MASTERY_SCORE_DIMENSIONS = (
    MasteryDimension.RECOGNITION,
    MasteryDimension.COMPREHENSION,
    MasteryDimension.LISTENING,
    MasteryDimension.RECALL,
    MasteryDimension.PRODUCTION,
    MasteryDimension.SPEAKING,
)


def mastery_payload_after_evidence(current: ConceptMastery | None, evidence: Evidence) -> dict:
    """Row payload after applying one Evidence item (non-atomic legacy write path)."""
    base = _empty_mastery(evidence.user_id, evidence.concept_id) if current is None else current.model_dump()
    dimension = evidence.dimension.value
    if evidence.dimension not in MASTERY_SCORE_DIMENSIONS:
        raise MasteryTargetError(f"Evidence dimension cannot update ConceptMastery: {dimension}")
    old_score = float(base[dimension])
    old_sample_count = int(base["sample_count"])
    old_weight = max(old_sample_count, 1)
    new_score = _bounded((old_score * old_weight + evidence.score * evidence.weight) / (old_weight + evidence.weight))
    base[dimension] = new_score
    base["sample_count"] = old_sample_count + 1
    base["confidence"] = _bounded(float(base["confidence"]) + (1 - float(base["confidence"])) * 0.15 * evidence.confidence)
    base["overall"] = _bounded(
        sum(float(base[item.value]) for item in MASTERY_SCORE_DIMENSIONS) / len(MASTERY_SCORE_DIMENSIONS)
    )
    base["state"] = _state_for_mastery(base)
    now = datetime.now(UTC).isoformat()
    base["last_seen_at"] = now
    base["last_assessed_at"] = now
    base["version"] = int(base.get("version", 0)) if current is None else int(base.get("version", 0)) + 1
    return _serialize_mastery_payload(base)


def skill_state_payload_after_contribution(current: LearnerSkillState | None, contribution: SkillContribution) -> dict:
    """Row payload after applying one SkillContribution (non-atomic legacy write path)."""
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
    return _serialize_skill_state(base)


def compute_mastery_target(current, evidence: list[Evidence]) -> ConceptMastery:
    base = _empty_mastery(evidence[0].user_id, evidence[0].concept_id) if current is None else current.model_dump()
    expected_version = int(base.get("version", 0))
    for item in evidence:
        dimension = item.dimension.value
        if item.dimension not in MASTERY_SCORE_DIMENSIONS:
            raise MasteryTargetError(f"Evidence dimension cannot update ConceptMastery: {dimension}")
        old_score = float(base[dimension])
        old_sample_count = int(base["sample_count"])
        old_weight = max(old_sample_count, 1)
        base[dimension] = _bounded((old_score * old_weight + item.score * item.weight) / (old_weight + item.weight))
        base["sample_count"] = old_sample_count + 1
        base["confidence"] = _bounded(
            float(base["confidence"]) + (1 - float(base["confidence"])) * 0.15 * item.confidence
        )
        base["overall"] = _bounded(
            sum(float(base[item.value]) for item in MASTERY_SCORE_DIMENSIONS) / len(MASTERY_SCORE_DIMENSIONS)
        )
        base["state"] = _state_for_mastery(base)
        now = datetime.now(UTC).isoformat()
        base["last_seen_at"] = now
        base["last_assessed_at"] = now
    base["version"] = expected_version if current is None else expected_version + 1
    return ConceptMastery(**_serialize_mastery_payload(base))


def compute_skill_target(current: LearnerSkillState | None, contribution: SkillContribution) -> LearnerSkillState:
    base = _empty_skill_state(contribution) if current is None else current.model_dump()
    expected_version = int(base.get("version", 0))
    old_score = float(base["score"])
    old_sample_count = int(base["sample_count"])
    old_weight = max(old_sample_count, 1)
    base["score"] = _bounded(
        (old_score * old_weight + contribution.evidence_score * contribution.evidence_weight)
        / (old_weight + contribution.evidence_weight)
    )
    base["sample_count"] = old_sample_count + 1
    base["confidence"] = _bounded(
        float(base["confidence"]) + (1 - float(base["confidence"])) * 0.15 * contribution.evidence_confidence
    )
    base["version"] = expected_version if current is None else expected_version + 1
    return LearnerSkillState(**_serialize_skill_state(base))


def mastery_commit_payload(current, target) -> dict:
    return {
        "expected_version": current.version if current is not None else None,
        "target": target.model_dump(mode="json"),
    }


def skill_commit_payload(current: LearnerSkillState | None, target: LearnerSkillState) -> dict:
    return {
        "expected_version": current.version if current is not None else None,
        "target": target.model_dump(mode="json"),
    }


def _empty_mastery(user_id: UUID, concept_id: UUID) -> dict:
    return {
        "user_id": user_id,
        "concept_id": concept_id,
        "recognition": 0,
        "comprehension": 0,
        "listening": 0,
        "recall": 0,
        "production": 0,
        "speaking": 0,
        "overall": 0,
        "confidence": 0,
        "state": MasteryState.UNKNOWN,
        "sample_count": 0,
    }


def _state_for_mastery(data: dict) -> str:
    sample_count = int(data["sample_count"])
    overall = float(data["overall"])
    confidence = float(data["confidence"])
    if sample_count <= 0:
        return MasteryState.UNKNOWN.value
    if sample_count == 1:
        return MasteryState.INTRODUCED.value
    if overall >= 0.85 and confidence >= 0.75 and sample_count >= 5:
        return MasteryState.MASTERED.value
    if overall >= 0.65 and confidence >= 0.45 and sample_count >= 3:
        return MasteryState.UNDERSTOOD.value
    if overall >= 0.35 or sample_count >= 2:
        return MasteryState.FAMILIAR.value
    return MasteryState.INTRODUCED.value


def _serialize_mastery_payload(data: dict) -> dict:
    payload = dict(data)
    payload.pop("created_at", None)
    payload.pop("updated_at", None)
    payload["user_id"] = str(payload["user_id"])
    payload["concept_id"] = str(payload["concept_id"])
    if isinstance(payload["state"], MasteryState):
        payload["state"] = payload["state"].value
    return payload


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
