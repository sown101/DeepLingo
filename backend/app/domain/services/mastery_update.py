from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.domain.models.assessment_application import AssessmentApplicationCommit, AssessmentApplicationStatus
from app.modules.identity.contracts import CurrentUser
from app.domain.models.knowledge import LearningObject
from app.domain.models.learner import (
    Assessment,
    AssessmentResult,
    Attempt,
    Evidence,
    LearningSession,
    SessionActivity,
)
from app.modules.learner.contracts import (
    LearnerSkillState,
    MasteryDimension,
    MasteryState,
    SkillContribution,
)
from app.modules.review.contracts import (
    ReviewUpdateContext,
    initial_review_state,
    ReviewSchedulingError,
    ReviewUpdatePolicy,
)
from app.domain.services.activity_evidence_policy import resolve_activity_policy
from app.domain.services.deterministic_assessment import DeterministicAssessmentError, DeterministicAssessmentService
from app.domain.services.semantic_assessment import (
    SEMANTIC_ACTIVITY_TYPES,
    SemanticAssessmentError,
    SemanticAssessmentService,
)
from app.modules.review.application.scheduler import ReviewScheduler
from app.domain.services.skill_aggregation import EvidenceSkillMapper, SkillAggregationError, SkillAggregator
from app.repositories.v3.assessment_applications import AssessmentApplicationConflict, AssessmentApplicationRepository
from app.repositories.v3.assessments import AssessmentRepository
from app.repositories.v3.attempts import AttemptRepository
from app.modules.learner.infrastructure.concept_mastery import ConceptMasteryRepository
from app.repositories.v3.concepts import ConceptRepository
from app.modules.learner.infrastructure.learner_skill_states import LearnerSkillStateRepository
from app.repositories.v3.learning_objects import LearningObjectRepository
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository
from app.repositories.v3.transcript_segments import TranscriptSegmentRepository
from app.repositories.v3.video_transcripts import VideoTranscriptRepository
from app.platform.llm.port import LLMProvider


class MasteryUpdateError(ValueError):
    pass


class MasteryPersistenceError(MasteryUpdateError):
    pass


MAX_APPLICATION_RETRIES = 3
MASTERY_SCORE_DIMENSIONS = (
    MasteryDimension.RECOGNITION,
    MasteryDimension.COMPREHENSION,
    MasteryDimension.LISTENING,
    MasteryDimension.RECALL,
    MasteryDimension.PRODUCTION,
    MasteryDimension.SPEAKING,
)


class MasteryEvidenceService:
    def __init__(
        self,
        *,
        attempts: AttemptRepository,
        assessments: AssessmentRepository,
        mastery: ConceptMasteryRepository,
        sessions: LearningSessionRepository,
        activities: SessionActivityRepository,
        learning_objects: LearningObjectRepository,
        skill_states: LearnerSkillStateRepository | None = None,
        concepts: ConceptRepository | None = None,
        transcript_segments: TranscriptSegmentRepository | None = None,
        transcripts: VideoTranscriptRepository | None = None,
        semantic_provider: LLMProvider | None = None,
        review_scheduler: ReviewScheduler | None = None,
        assessment_applications: AssessmentApplicationRepository | None = None,
    ):
        self.attempts = attempts
        self.assessments = assessments
        self.mastery = mastery
        self.skill_states = skill_states
        self.concepts = concepts
        self.transcript_segments = transcript_segments
        self.transcripts = transcripts
        self.semantic_provider = semantic_provider
        self.review_scheduler = review_scheduler
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.assessment_applications = assessment_applications

    def assess_attempt(self, current_user: CurrentUser, attempt_id: UUID) -> AssessmentResult:
        try:
            assessment_result = self._assessment_service_for_attempt(current_user, attempt_id).assess_attempt(
                current_user,
                attempt_id,
            )
        except (DeterministicAssessmentError, SemanticAssessmentError) as exc:
            raise MasteryUpdateError(str(exc)) from exc

        activity, learning_session = self._get_authorized_activity_with_session(
            current_user,
            assessment_result.attempt.activity_id,
        )
        grounding = self._ground_activity(activity)
        if self.assessment_applications is not None and assessment_result.assessment is not None:
            return self._apply_assessment_effects_atomically(
                current_user=current_user,
                assessment_result=assessment_result,
                activity=activity,
                learning_session=learning_session,
                grounding=grounding,
            )
        if assessment_result.status == "reused":
            return AssessmentResult(
                attempt=assessment_result.attempt,
                assessment=assessment_result.assessment,
                evidence=assessment_result.evidence,
                mastery=self.mastery.get_for_user(user_id=current_user.id, concept_id=grounding.concept_id)
                if assessment_result.evidence
                else None,
                skill_contributions=[],
                skill_states=[],
                status="reused",
                messages=["Existing assessment reused; mastery was not updated again."],
            )
        if assessment_result.status != "created" or not assessment_result.evidence:
            return assessment_result

        evidence = assessment_result.evidence
        unsupported_dimensions = [item.dimension for item in evidence if item.dimension not in MASTERY_SCORE_DIMENSIONS]
        if unsupported_dimensions:
            raise MasteryUpdateError(
                "Evidence dimension cannot update ConceptMastery: "
                + ", ".join(dimension.value for dimension in unsupported_dimensions)
            )
        skill_contributions = []
        if self.skill_states is not None and self.concepts is not None:
            concept = self.concepts.get_by_id(grounding.concept_id)
            if concept is None:
                raise MasteryUpdateError("Concept not found for skill aggregation")
            try:
                skill_contributions = [
                    contribution
                    for item in evidence
                    for contribution in EvidenceSkillMapper().map(
                        evidence=item,
                        activity=activity,
                        concept=concept,
                        language_code=concept.language_code,
                    )
                ]
            except SkillAggregationError as exc:
                raise MasteryUpdateError(str(exc)) from exc
        try:
            updated_mastery = None
            for item in evidence:
                updated_mastery = MasteryUpdater(self.mastery).apply(item)
        except Exception as exc:
            raise MasteryPersistenceError(
                "Assessment was persisted but mastery update failed; assessment and mastery are not atomic with current infrastructure."
            ) from exc
        skill_states = []
        if self.skill_states is not None and self.concepts is not None:
            aggregator = SkillAggregator(self.skill_states)
            skill_states = [aggregator.apply(contribution) for contribution in skill_contributions]
        review_decision = None
        review_schedule = None
        if self.review_scheduler is not None and assessment_result.assessment is not None:
            review_decision = ReviewUpdatePolicy().decide(
                ReviewUpdateContext(
                    current_user_id=current_user.id,
                    activity=activity,
                    attempt=assessment_result.attempt,
                    learning_session=_session_with_activity_review_provenance(learning_session, activity),
                    assessment=assessment_result.assessment,
                    evidence=evidence,
                    assessment_status=assessment_result.status,
                )
            )
            try:
                review_schedule = self.review_scheduler.apply(review_decision)
            except ReviewSchedulingError as exc:
                raise MasteryPersistenceError(
                    "Assessment and mastery were persisted but review scheduling failed; assessment, mastery, skill, and review state are not atomic with current infrastructure."
                ) from exc
        return AssessmentResult(
            attempt=assessment_result.attempt,
            assessment=assessment_result.assessment,
            evidence=evidence,
            mastery=updated_mastery,
            skill_contributions=skill_contributions,
            skill_states=skill_states,
            review_update=review_decision.model_dump(mode="json") if review_decision is not None else None,
            review_schedule=review_schedule.model_dump(mode="json") if review_schedule is not None else None,
            status="created",
        )

    def _apply_assessment_effects_atomically(
        self,
        *,
        current_user: CurrentUser,
        assessment_result: AssessmentResult,
        activity: SessionActivity,
        learning_session: LearningSession,
        grounding: "_Grounding",
    ) -> AssessmentResult:
        assessment = assessment_result.assessment
        if assessment is None or assessment.id is None or assessment_result.attempt.id is None:
            raise MasteryUpdateError("Assessment application requires persistent Attempt and Assessment identity")
        last_conflict: Exception | None = None
        for attempt_index in range(1, MAX_APPLICATION_RETRIES + 1):
            try:
                return self._apply_assessment_effects_once(
                    current_user=current_user,
                    assessment_result=assessment_result,
                    activity=activity,
                    learning_session=learning_session,
                    grounding=grounding,
                    attempt_index=attempt_index,
                )
            except AssessmentApplicationConflict as exc:
                last_conflict = exc
            except Exception as exc:
                raise MasteryPersistenceError(
                    "Assessment application failed before commit; learner-state effects remain retryable."
                ) from exc
        raise MasteryPersistenceError(
            "Assessment application conflicted after bounded retries; learner-state effects remain retryable."
        ) from last_conflict

    def _apply_assessment_effects_once(
        self,
        *,
        current_user: CurrentUser,
        assessment_result: AssessmentResult,
        activity: SessionActivity,
        learning_session: LearningSession,
        grounding: "_Grounding",
        attempt_index: int,
    ) -> AssessmentResult:
        assessment = assessment_result.assessment
        if assessment is None or assessment.id is None or assessment_result.attempt.id is None:
            raise MasteryUpdateError("Assessment application requires persistent Attempt and Assessment identity")
        evidence = assessment_result.evidence
        if not evidence:
            application = self.assessment_applications.apply(
                AssessmentApplicationCommit(
                    user_id=current_user.id,
                    assessment_id=assessment.id,
                    attempt_id=assessment_result.attempt.id,
                    metadata={
                        "application_version": "5g10g1-assessment-application",
                        "effects": "none",
                        "attempt": attempt_index,
                        "assessment_status": assessment_result.status,
                    },
                )
            )
            return AssessmentResult(
                attempt=assessment_result.attempt,
                assessment=assessment,
                evidence=[],
                mastery=None,
                skill_contributions=[],
                skill_states=[],
                status="reused" if application.status == AssessmentApplicationStatus.REUSED else assessment_result.status,
                messages=[f"Assessment application {application.status.value} by 5G-10G-1."],
            )

        unsupported_dimensions = [item.dimension for item in evidence if item.dimension not in MASTERY_SCORE_DIMENSIONS]
        if unsupported_dimensions:
            raise MasteryUpdateError(
                "Evidence dimension cannot update ConceptMastery: "
                + ", ".join(dimension.value for dimension in unsupported_dimensions)
            )
        skill_contributions = self._skill_contributions(evidence=evidence, activity=activity, grounding=grounding)
        current_mastery = self.mastery.get_for_user(user_id=current_user.id, concept_id=grounding.concept_id)
        updated_mastery = _compute_mastery_target(current_mastery, evidence)
        skill_state_pairs = self._compute_skill_targets(skill_contributions)
        review_decision = None
        review_schedule = None
        review_transition = None
        if self.review_scheduler is not None:
            review_decision = ReviewUpdatePolicy().decide(
                ReviewUpdateContext(
                    current_user_id=current_user.id,
                    activity=activity,
                    attempt=assessment_result.attempt,
                    learning_session=_session_with_activity_review_provenance(learning_session, activity),
                    assessment=assessment,
                    evidence=evidence,
                    assessment_status="created",
                )
            )
            if review_decision.status.value == "update":
                review_transition, review_schedule = self._review_transition_payload(
                    review_decision,
                    allow_initial=(
                        learning_session.type == "practice"
                        and isinstance(learning_session.goal, dict)
                        and learning_session.goal.get("origin") == "video_learning"
                    ),
                )

        application = self.assessment_applications.apply(
            AssessmentApplicationCommit(
                user_id=current_user.id,
                assessment_id=assessment.id,
                attempt_id=assessment_result.attempt.id,
                mastery=_mastery_commit_payload(current_mastery, updated_mastery),
                skill_states=[_skill_commit_payload(current, target) for current, target in skill_state_pairs],
                review_transition=review_transition,
                metadata={
                    "application_version": "5g10g1-assessment-application",
                    "attempt": attempt_index,
                    "assessment_status": assessment_result.status,
                    "fsrs": "python_fsrs_adapter",
                },
            )
        )
        status = "reused" if application.status == AssessmentApplicationStatus.REUSED else "created"
        return AssessmentResult(
            attempt=assessment_result.attempt,
            assessment=assessment,
            evidence=evidence,
            mastery=updated_mastery,
            skill_contributions=skill_contributions,
            skill_states=[target for _, target in skill_state_pairs],
            review_update=review_decision.model_dump(mode="json") if review_decision is not None else None,
            review_schedule=review_schedule.model_dump(mode="json") if review_schedule is not None else None,
            status=status,
            messages=[f"Assessment application {application.status.value} by 5G-10G-1."],
        )

    def _skill_contributions(
        self,
        *,
        evidence: list[Evidence],
        activity: SessionActivity,
        grounding: "_Grounding",
    ) -> list[SkillContribution]:
        if self.skill_states is None or self.concepts is None:
            return []
        concept = self.concepts.get_by_id(grounding.concept_id)
        if concept is None:
            raise MasteryUpdateError("Concept not found for skill aggregation")
        try:
            return [
                contribution
                for item in evidence
                for contribution in EvidenceSkillMapper().map(
                    evidence=item,
                    activity=activity,
                    concept=concept,
                    language_code=concept.language_code,
                )
            ]
        except SkillAggregationError as exc:
            raise MasteryUpdateError(str(exc)) from exc

    def _compute_skill_targets(
        self,
        skill_contributions: list[SkillContribution],
    ) -> list[tuple[LearnerSkillState | None, LearnerSkillState]]:
        if self.skill_states is None:
            return []
        current_by_key: dict[tuple[UUID, str, str], LearnerSkillState | None] = {}
        target_by_key: dict[tuple[UUID, str, str], LearnerSkillState] = {}
        for contribution in skill_contributions:
            key = (contribution.user_id, contribution.language_code, contribution.skill.value)
            current = target_by_key.get(key)
            if current is None:
                loaded = self.skill_states.get_for_user(
                    user_id=contribution.user_id,
                    language_code=contribution.language_code,
                    skill=contribution.skill.value,
                )
                current_by_key[key] = loaded
                current = loaded
            target_by_key[key] = _compute_skill_target(current, contribution)
        return [(current_by_key[key], target) for key, target in target_by_key.items()]

    def _review_transition_payload(self, review_decision, *, allow_initial: bool = False):
        state = self.review_scheduler.review_states.get_for_user(
            user_id=review_decision.user_id,
            concept_id=review_decision.concept_id,
            review_mode=review_decision.review_mode,
        )
        create_initial = state is None and allow_initial
        if create_initial:
            state = initial_review_state(
                user_id=review_decision.user_id,
                concept_id=review_decision.concept_id,
                review_mode=review_decision.review_mode,
            ).model_copy(update={"id": uuid4()})
        if state is None or state.id is None:
            raise MasteryPersistenceError("ReviewState not found for accepted review update")
        transition = self.review_scheduler.adapter.apply(review_state=state, grade=review_decision.grade)
        from app.modules.review.contracts import (
            ReviewEvent,
            ReviewSchedulingResult,
            scheduling_snapshot,
            serialize_review_event_for_insert,
        )

        review_event = ReviewEvent(
            review_state_id=state.id,
            assessment_id=review_decision.assessment_id,
            attempt_id=review_decision.attempt_id,
            review_mode=review_decision.review_mode,
            rating=review_decision.grade,
            previous_scheduling_state=scheduling_snapshot(transition.previous_state),
            resulting_scheduling_state=scheduling_snapshot(transition.review_state),
            reviewed_at=transition.reviewed_at,
            provenance=review_decision.provenance,
        )
        payload = {
            "expected_review_state_version": state.version,
            "review_state": transition.review_state.model_dump(mode="json", by_alias=True),
            "review_event": serialize_review_event_for_insert(review_event),
        }
        if create_initial:
            payload["initial_review_state"] = state.model_dump(mode="json", by_alias=True)
        return payload, ReviewSchedulingResult(
            decision=review_decision,
            previous_state=transition.previous_state,
            review_state=transition.review_state,
            review_event=review_event,
        )

    def _assessment_service_for_attempt(self, current_user: CurrentUser, attempt_id: UUID):
        attempt = self.attempts.get_for_user(attempt_id=attempt_id, user_id=current_user.id)
        if attempt is None:
            raise MasteryUpdateError("Attempt not found for current user")
        activity = self._get_authorized_activity(current_user, attempt.activity_id)
        if (
            activity.activity_type in SEMANTIC_ACTIVITY_TYPES
            and self.semantic_provider is not None
            and self.concepts is not None
            and self.transcript_segments is not None
        ):
            return SemanticAssessmentService(
                attempts=self.attempts,
                assessments=self.assessments,
                sessions=self.sessions,
                activities=self.activities,
                learning_objects=self.learning_objects,
                concepts=self.concepts,
                transcript_segments=self.transcript_segments,
                transcripts=self.transcripts,
                provider=self.semantic_provider,
            )
        return DeterministicAssessmentService(
            attempts=self.attempts,
            assessments=self.assessments,
            sessions=self.sessions,
            activities=self.activities,
            learning_objects=self.learning_objects,
            concepts=self.concepts,
        )

    def _get_authorized_activity(self, current_user: CurrentUser, activity_id: UUID) -> SessionActivity:
        activity, _ = self._get_authorized_activity_with_session(current_user, activity_id)
        return activity

    def _get_authorized_activity_with_session(
        self,
        current_user: CurrentUser,
        activity_id: UUID,
    ) -> tuple[SessionActivity, LearningSession]:
        activity = self.activities.get_by_id(activity_id)
        if activity is None:
            raise MasteryUpdateError("Activity not found")
        session = self.sessions.get_for_user(session_id=activity.session_id, user_id=current_user.id)
        if session is None:
            raise MasteryUpdateError("Activity does not belong to current user")
        return activity, session

    def _ground_activity(self, activity: SessionActivity) -> "_Grounding":
        learning_object: LearningObject | None = None
        if activity.learning_object_id:
            learning_object = self.learning_objects.get_by_id(activity.learning_object_id)
            if learning_object is None:
                raise MasteryUpdateError("LearningObject not found for activity")
        concept_id = activity.concept_id or (learning_object.concept_id if learning_object else None)
        if concept_id is None:
            raise MasteryUpdateError("Activity is not grounded to a Concept")
        if learning_object and activity.concept_id and activity.concept_id != learning_object.concept_id:
            raise MasteryUpdateError("Activity concept does not match LearningObject concept")
        return _Grounding(concept_id=concept_id, learning_object_id=activity.learning_object_id)

    def _evidence_from_assessment(
        self,
        *,
        attempt: Attempt,
        assessment: Assessment,
        activity: SessionActivity,
        grounding: "_Grounding",
    ) -> list[Evidence]:
        evidence_rows = assessment.feedback.get("evidence") if assessment.feedback else None
        if isinstance(evidence_rows, list) and evidence_rows:
            return [Evidence.model_validate(row) for row in evidence_rows]
        if assessment.overall_score is None:
            return []
        policy = resolve_activity_policy(activity.activity_type)
        dimensions = policy.evidence_dimensions
        if not dimensions:
            return []
        return [
            Evidence(
                user_id=attempt.user_id,
                concept_id=grounding.concept_id,
                attempt_id=attempt.id,
                assessment_id=assessment.id,
                activity_id=activity.id,
                learning_object_id=grounding.learning_object_id,
                dimension=dimensions[0],
                score=assessment.overall_score,
                weight=policy.evidence_weight,
                confidence=policy.assessment_confidence,
            )
        ]


class MasteryUpdater:
    def __init__(self, repository: ConceptMasteryRepository):
        self.repository = repository

    def apply(self, evidence: Evidence):
        current = self.repository.get_for_user(user_id=evidence.user_id, concept_id=evidence.concept_id)
        base = _empty_mastery(evidence.user_id, evidence.concept_id) if current is None else current.model_dump()
        dimension = evidence.dimension.value
        if evidence.dimension not in MASTERY_SCORE_DIMENSIONS:
            raise MasteryUpdateError(f"Evidence dimension cannot update ConceptMastery: {dimension}")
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
        return self.repository.upsert_for_user(_serialize_mastery_payload(base))


def _compute_mastery_target(current, evidence: list[Evidence]):
    base = _empty_mastery(evidence[0].user_id, evidence[0].concept_id) if current is None else current.model_dump()
    expected_version = int(base.get("version", 0))
    for item in evidence:
        dimension = item.dimension.value
        if item.dimension not in MASTERY_SCORE_DIMENSIONS:
            raise MasteryUpdateError(f"Evidence dimension cannot update ConceptMastery: {dimension}")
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
    from app.modules.learner.contracts import ConceptMastery

    return ConceptMastery(**_serialize_mastery_payload(base))


def _compute_skill_target(current: LearnerSkillState | None, contribution: SkillContribution) -> LearnerSkillState:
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


def _mastery_commit_payload(current, target) -> dict:
    return {
        "expected_version": current.version if current is not None else None,
        "target": target.model_dump(mode="json"),
    }


def _skill_commit_payload(current: LearnerSkillState | None, target: LearnerSkillState) -> dict:
    return {
        "expected_version": current.version if current is not None else None,
        "target": target.model_dump(mode="json"),
    }


class _Grounding:
    def __init__(self, *, concept_id: UUID, learning_object_id: UUID | None):
        self.concept_id = concept_id
        self.learning_object_id = learning_object_id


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
    from app.modules.learner.contracts import SkillType

    payload = dict(data)
    payload.pop("updated_at", None)
    payload["user_id"] = str(payload["user_id"])
    if isinstance(payload["skill"], SkillType):
        payload["skill"] = payload["skill"].value
    return payload


def _bounded(value: float) -> float:
    return round(min(max(value, 0), 1), 3)


def _session_with_activity_review_provenance(session: LearningSession, activity: SessionActivity) -> LearningSession:
    session_copy = session.model_copy(deep=True)
    object.__setattr__(session_copy, "_review_activity", activity)
    return session_copy
