from __future__ import annotations

from uuid import UUID, uuid4

from app.modules.identity.contracts import CurrentUser
from app.modules.assessment.domain.models import AssessmentResult, Attempt, Evidence
from app.modules.learning.contracts import SessionActivity
from app.modules.learner.contracts import MasteryDimension
from app.modules.assessment.domain.evidence_policy import (
    assessment_payload,
    derive_evidence,
    evaluate_activity_attempt,
    resolve_activity_policy,
)
from app.modules.assessment.application.ports import (
    AssessmentStore,
    AttemptStore,
    ConceptReader,
    LearningObjectReader,
    LearningSessionReader,
    SessionActivityReader,
    TranscriptSegmentReader,
)


DETERMINISTIC_ASSESSMENT_VERSION = "5g8a-deterministic-assessment"
MATERIALIZED_ACTIVITY_STATUS = "active"
SUPPORTED_DETERMINISTIC_DIMENSIONS = (
    MasteryDimension.RECOGNITION,
    MasteryDimension.RECALL,
    MasteryDimension.LISTENING,
)
FORBIDDEN_RESPONSE_KEYS = {
    "score",
    "correct",
    "correctness",
    "confidence",
    "evidence",
    "mastery",
    "skill",
    "skill_state",
    "assessment",
    "expected_answer",
    "expected_response",
    "correct_option",
    "correct_option_text",
}


class DeterministicAssessmentError(ValueError):
    pass


class DeterministicAssessmentService:
    def __init__(
        self,
        *,
        attempts: AttemptStore,
        assessments: AssessmentStore,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader | None = None,
        transcript_segments: TranscriptSegmentReader | None = None,
    ):
        self.attempts = attempts
        self.assessments = assessments
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.concepts = concepts
        self.transcript_segments = transcript_segments

    def assess_attempt(self, current_user: CurrentUser, attempt_id: UUID) -> AssessmentResult:
        attempt = self.attempts.get_for_user(attempt_id=attempt_id, user_id=current_user.id)
        if attempt is None:
            raise DeterministicAssessmentError("Attempt not found for current user")
        if attempt.id is None:
            raise DeterministicAssessmentError("Attempt is missing persistent identity")

        activity = self._get_authorized_activity(current_user, attempt.activity_id)
        grounding = self._ground_activity(activity)
        response_attempt = _safe_attempt_for_response(attempt)
        existing_assessment = self.assessments.get_first_for_attempt(attempt.id)
        if existing_assessment:
            evidence = self.evidence_from_assessment(
                attempt=attempt,
                assessment=existing_assessment,
                activity=activity,
                grounding=grounding,
            )
            return AssessmentResult(
                attempt=response_attempt,
                assessment=existing_assessment,
                evidence=evidence,
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing assessment reused; mastery was not updated by DeterministicAssessmentService."],
            )

        policy = resolve_activity_policy(activity.activity_type)
        deterministic_assessment = evaluate_activity_attempt(policy, activity, attempt)
        if deterministic_assessment.status != "assessed":
            return AssessmentResult(
                attempt=response_attempt,
                assessment=None,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status=deterministic_assessment.status,
                messages=[deterministic_assessment.reason],
            )

        evidence = derive_evidence(
            policy=policy,
            assessment=deterministic_assessment,
            user_id=current_user.id,
            concept_id=grounding.concept_id,
            attempt_id=attempt.id,
            assessment_id=uuid4(),
            activity_id=activity.id,
            learning_object_id=grounding.learning_object_id,
        )
        unsupported_dimensions = [item.dimension for item in evidence if item.dimension not in SUPPORTED_DETERMINISTIC_DIMENSIONS]
        if unsupported_dimensions:
            raise DeterministicAssessmentError(
                "Evidence dimension is not supported by deterministic assessment: "
                + ", ".join(dimension.value for dimension in unsupported_dimensions)
            )
        assessment_id = evidence[0].assessment_id if evidence else uuid4()
        write = self.assessments.insert_authoritative_for_attempt(
            assessment_payload(
                assessment_id=assessment_id,
                attempt=attempt,
                policy=policy,
                assessment=deterministic_assessment,
                evidence=evidence,
            )
        )
        assessment = write.assessment
        if not write.created:
            reused_evidence = self.evidence_from_assessment(
                attempt=attempt,
                assessment=assessment,
                activity=activity,
                grounding=grounding,
            )
            return AssessmentResult(
                attempt=response_attempt,
                assessment=assessment,
                evidence=reused_evidence,
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing assessment reused after authoritative attempt-level write."],
            )
        return AssessmentResult(
            attempt=response_attempt,
            assessment=assessment,
            evidence=evidence,
            mastery=None,
            skill_contributions=[],
            skill_states=[],
            status="created",
            messages=[f"Assessment created by {DETERMINISTIC_ASSESSMENT_VERSION}."],
        )

    def _get_authorized_activity(self, current_user: CurrentUser, activity_id: UUID) -> SessionActivity:
        activity = self.activities.get_by_id(activity_id)
        if activity is None:
            raise DeterministicAssessmentError("Activity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise DeterministicAssessmentError("Activity does not belong to current user")
        if activity.status != MATERIALIZED_ACTIVITY_STATUS or not activity.prompt_payload:
            raise DeterministicAssessmentError("Activity is not materialized for assessment")
        return activity

    def _ground_activity(self, activity: SessionActivity) -> "_AssessmentGrounding":
        if activity.learning_object_id is None and activity.example_sentence_id is None and _is_meaning_form(activity):
            # M1 S7d: a Quick review "choose the meaning" question is grounded to its Concept only.
            if activity.concept_id is None:
                raise DeterministicAssessmentError("Activity is not grounded to a Concept")
            if self.concepts is not None and self.concepts.get_by_id(activity.concept_id) is None:
                raise DeterministicAssessmentError("Concept not found for activity")
            return _AssessmentGrounding(concept_id=activity.concept_id, learning_object_id=None)
        if activity.learning_object_id is None and activity.example_sentence_id is not None:
            # ADR-020 section 7: an example practice is grounded to a Concept and an
            # ExampleSentence; there is no LearningObject.
            if activity.concept_id is None:
                raise DeterministicAssessmentError("Activity is not grounded to a Concept")
            if self.concepts is not None and self.concepts.get_by_id(activity.concept_id) is None:
                raise DeterministicAssessmentError("Concept not found for activity")
            return _AssessmentGrounding(concept_id=activity.concept_id, learning_object_id=None)
        if activity.learning_object_id is None:
            raise DeterministicAssessmentError("Activity is not grounded to a LearningObject")
        learning_object = self.learning_objects.get_by_id(activity.learning_object_id)
        if learning_object is None:
            raise DeterministicAssessmentError("LearningObject not found for activity")
        concept_id = activity.concept_id or learning_object.concept_id
        if concept_id is None:
            raise DeterministicAssessmentError("Activity is not grounded to a Concept")
        if activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise DeterministicAssessmentError("Activity concept does not match LearningObject concept")
        if self.concepts is not None:
            concept = self.concepts.get_by_id(concept_id)
            if concept is None:
                raise DeterministicAssessmentError("Concept not found for activity")
        if self.transcript_segments is not None:
            segment = self.transcript_segments.get_by_id(learning_object.transcript_segment_id)
            if segment is None:
                raise DeterministicAssessmentError("TranscriptSegment not found for activity")
        return _AssessmentGrounding(concept_id=concept_id, learning_object_id=learning_object.id)

    def evidence_from_assessment(
        self,
        *,
        attempt: Attempt,
        assessment,
        activity: SessionActivity,
        grounding: "_AssessmentGrounding",
    ) -> list[Evidence]:
        evidence_rows = assessment.feedback.get("evidence") if assessment.feedback else None
        if isinstance(evidence_rows, list) and evidence_rows:
            return [Evidence.model_validate(row) for row in evidence_rows]
        if assessment.overall_score is None:
            return []
        policy = resolve_activity_policy(activity.activity_type)
        return [
            Evidence(
                user_id=attempt.user_id,
                concept_id=grounding.concept_id,
                attempt_id=attempt.id,
                assessment_id=assessment.id,
                activity_id=activity.id,
                learning_object_id=grounding.learning_object_id,
                dimension=dimension,
                score=assessment.overall_score,
                weight=policy.evidence_weight,
                confidence=policy.assessment_confidence,
                provenance=policy.evaluator_type or f"policy_{policy.activity_type.value}",
            )
            for dimension in policy.evidence_dimensions
        ]


class _AssessmentGrounding:
    def __init__(self, *, concept_id: UUID, learning_object_id: UUID | None):
        self.concept_id = concept_id
        self.learning_object_id = learning_object_id


def _safe_attempt_for_response(attempt: Attempt) -> Attempt:
    response_payload = {
        key: value
        for key, value in attempt.response_payload.items()
        if key not in FORBIDDEN_RESPONSE_KEYS
    }
    return attempt.model_copy(deep=True, update={"response_payload": response_payload})


def _is_meaning_form(activity: SessionActivity) -> bool:
    """The stored Quick review form without a sentence (its provenance names no source sentence)."""
    provenance = ((activity.prompt_payload or {}).get("_materialization") or {}).get("provenance")
    return (isinstance(provenance, dict) and provenance.get("question_form") == "meaning"
            and provenance.get("source_concept_id") == str(activity.concept_id)
            and not provenance.get("source_example_sentence_id") and not provenance.get("source_learning_object_id"))
