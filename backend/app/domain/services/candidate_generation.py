from app.domain.models.activity_policy import ActivityEvidencePolicy
from app.domain.models.knowledge import Concept, LearningObject
from app.domain.models.learner import ActivityType
from app.domain.models.planner import PlannerCandidate
from app.domain.services.activity_evidence_policy import resolve_activity_policy


class CandidateGenerationError(ValueError):
    pass


STRUCTURALLY_GENERATABLE_ACTIVITY_TYPES: dict[ActivityType, str] = {
    ActivityType.WATCH: "LearningObject has a source segment that can be watched as exposure.",
    ActivityType.NOTICE: "LearningObject evidence text can support a noticing opportunity.",
    ActivityType.MCQ: "LearningObject evidence text can support a future recognition question.",
    ActivityType.CLOZE: "LearningObject evidence text can support a future cloze opportunity.",
    ActivityType.DICTATION: "LearningObject source timing can support a future dictation opportunity.",
}

DEFAULT_ACTIVITY_ORDER = (
    ActivityType.WATCH,
    ActivityType.NOTICE,
    ActivityType.MCQ,
    ActivityType.CLOZE,
    ActivityType.DICTATION,
)


class CandidateGenerator:
    def generate(
        self,
        *,
        learning_object: LearningObject,
        concept: Concept,
        target_language_code: str,
    ) -> list[PlannerCandidate]:
        language_code = _normalize_language(target_language_code)
        concept_language = _normalize_language(concept.language_code)
        if not language_code:
            raise CandidateGenerationError("Candidate generation requires a trusted target language")
        if concept.id != learning_object.concept_id:
            raise CandidateGenerationError("LearningObject concept_id does not match trusted Concept")
        if concept_language != language_code:
            raise CandidateGenerationError("LearningObject Concept language does not match trusted target language")
        if learning_object.id is None:
            raise CandidateGenerationError("LearningObject id is required for deterministic candidate identity")
        if not (learning_object.evidence_text or "").strip():
            raise CandidateGenerationError("LearningObject evidence_text is required for candidate generation")

        requested_activity_types = _activity_types_for_learning_object(learning_object)
        candidates: list[PlannerCandidate] = []
        omitted: dict[str, str] = {}
        for activity_type in requested_activity_types:
            policy = resolve_activity_policy(activity_type)
            reason = STRUCTURALLY_GENERATABLE_ACTIVITY_TYPES.get(activity_type)
            if reason is None:
                omitted[activity_type.value] = "No structural candidate-generation rule exists for this activity type."
                continue
            if activity_type == ActivityType.DICTATION and (learning_object.start_ms is None or learning_object.end_ms is None):
                omitted[activity_type.value] = "Dictation requires source segment timing."
                continue
            candidates.append(
                _candidate(
                    learning_object=learning_object,
                    activity_type=activity_type,
                    language_code=language_code,
                    policy=policy,
                    reason=reason,
                    omitted=omitted,
                )
            )
        return candidates


def _candidate(
    *,
    learning_object: LearningObject,
    activity_type: ActivityType,
    language_code: str,
    policy: ActivityEvidencePolicy,
    reason: str,
    omitted: dict[str, str],
) -> PlannerCandidate:
    variant_key = "default"
    return PlannerCandidate(
        candidate_id=f"{learning_object.id}:{activity_type.value}:{variant_key}",
        learning_object_id=learning_object.id,
        concept_id=learning_object.concept_id,
        activity_type=activity_type,
        language_code=language_code,
        learning_object=learning_object,
        evidence_policies=[policy],
        candidate_reason=reason,
        variant_key=variant_key,
        generation_metadata={
            "generator": "round_5b",
            "source": "learning_object",
            "transcript_segment_id": str(learning_object.transcript_segment_id),
            "video_id": str(learning_object.video_id),
            "omitted_activity_types": omitted,
        },
    )


def _activity_types_for_learning_object(learning_object: LearningObject) -> list[ActivityType]:
    raw_types = learning_object.supported_activity_types or [activity_type.value for activity_type in DEFAULT_ACTIVITY_ORDER]
    activity_types: list[ActivityType] = []
    for raw_type in raw_types:
        try:
            activity_type = ActivityType(raw_type)
        except ValueError as exc:
            raise CandidateGenerationError(f"Unknown supported activity type on LearningObject: {raw_type}") from exc
        if activity_type not in activity_types:
            activity_types.append(activity_type)
    return activity_types


def _normalize_language(language_code: str) -> str:
    return (language_code or "").strip().casefold()
