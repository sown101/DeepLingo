import logging
from uuid import UUID, uuid4

from app.modules.assessment.domain.application_commit import (
    AssessmentApplicationCommit,
    AssessmentApplicationStatus,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.content.contracts import LearningObject
from app.modules.assessment.domain.models import AssessmentResult
from app.modules.learning.contracts import LearningSession, SessionActivity, takes_no_answer
from app.modules.review.contracts import (
    ReviewUpdateContext,
    initial_review_state,
    ReviewUpdatePolicy,
)
from app.modules.assessment.domain.quick_review import (
    QUICK_REVIEW_ORIGIN,
    QUICK_REVIEW_POLICY_VERSION,
    is_quick_review,
    review_opportunity_open,
)
from app.modules.assessment.application.deterministic import (
    DeterministicAssessmentError,
    DeterministicAssessmentService,
)
from app.modules.assessment.application.ports import (
    AssessmentApplicationConflict,
    AssessmentApplicationStore,
    AssessmentStore,
    AttemptStore,
    ConceptReader,
    LearningObjectReader,
    LearningSessionReader,
    RecognitionRecorder,
    ReviewSchedulingPort,
    SessionActivityReader,
)


logger = logging.getLogger(__name__)


class MasteryUpdateError(ValueError):
    pass


class MasteryPersistenceError(MasteryUpdateError):
    pass


MAX_APPLICATION_RETRIES = 3


class MasteryEvidenceService:
    def __init__(
        self,
        *,
        attempts: AttemptStore,
        assessments: AssessmentStore,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        concepts: ConceptReader | None = None,
        review_scheduler: ReviewSchedulingPort | None = None,
        assessment_applications: AssessmentApplicationStore,
        recognition: RecognitionRecorder | None = None,
    ):
        self.attempts = attempts
        self.assessments = assessments
        self.concepts = concepts
        self.review_scheduler = review_scheduler
        self.sessions = sessions
        self.activities = activities
        self.learning_objects = learning_objects
        self.assessment_applications = assessment_applications
        self.recognition = recognition

    def assess_attempt(self, current_user: CurrentUser, attempt_id: UUID) -> AssessmentResult:
        try:
            assessment_result = self._assessment_service_for_attempt(current_user, attempt_id).assess_attempt(
                current_user,
                attempt_id,
            )
        except DeterministicAssessmentError as exc:
            raise MasteryUpdateError(str(exc)) from exc

        activity, learning_session = self._get_authorized_activity_with_session(
            current_user,
            assessment_result.attempt.activity_id,
        )
        grounding = self._ground_activity(activity)
        if assessment_result.assessment is None:
            return assessment_result  # nothing authoritative to apply
        return self._apply_assessment_effects_atomically(
            current_user=current_user,
            assessment_result=assessment_result,
            activity=activity,
            learning_session=learning_session,
            grounding=grounding,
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
        if assessment.overall_score is None:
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
                status="reused" if application.status == AssessmentApplicationStatus.REUSED else assessment_result.status,
                messages=[f"Assessment application {application.status.value} by 5G-10G-1."],
            )

        # The answer reaches ReviewState only (and the assessment application record).
        quick_review = is_quick_review(learning_session)
        if quick_review and self.review_scheduler is None:
            raise MasteryPersistenceError("Quick review requires review scheduling")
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
                    concept_id=grounding.concept_id,
                    learning_object_id=grounding.learning_object_id,
                    assessment_status="created",
                )
            )
            if review_decision.status.value == "update":
                review_transition, review_schedule = self._review_transition_payload(
                    review_decision,
                    allow_initial=(
                        learning_session.type == "practice"
                        and isinstance(learning_session.goal, dict)
                        and learning_session.goal.get("origin") in {
                            "video_learning", "known_check", "example_practice", QUICK_REVIEW_ORIGIN}
                    ),
                    opportunity=activity if quick_review else None,
                )

        metadata = {
            "application_version": "5g10g1-assessment-application",
            "attempt": attempt_index,
            "assessment_status": assessment_result.status,
            "fsrs": "python_fsrs_adapter",
        }
        if quick_review:
            metadata.update({"policy": QUICK_REVIEW_POLICY_VERSION,
                             "effects": "review_state" if review_transition else "practice_only"})
        application = self.assessment_applications.apply(
            AssessmentApplicationCommit(
                user_id=current_user.id,
                assessment_id=assessment.id,
                attempt_id=assessment_result.attempt.id,
                review_transition=review_transition,
                metadata=metadata,
            )
        )
        status = "reused" if application.status == AssessmentApplicationStatus.REUSED else "created"
        if quick_review and self.recognition is not None and application.status != AssessmentApplicationStatus.REUSED:
            # L1a: one `recognition` event per graded answer, after the commit; its own failure is logged only.
            try:
                self.recognition.record_recognition(
                    current_user.id, grounding.concept_id,
                    correct=assessment.overall_score >= 0.5, attempt_id=assessment_result.attempt.id)
            except Exception:  # noqa: BLE001 - the answer is already committed
                logger.warning("recognition event not recorded concept_id=%s", grounding.concept_id, exc_info=True)
        return AssessmentResult(
            attempt=assessment_result.attempt,
            assessment=assessment,
            review_update=review_decision.model_dump(mode="json") if review_decision is not None else None,
            review_schedule=review_schedule.model_dump(mode="json") if review_schedule is not None else None,
            status=status,
            messages=[f"Assessment application {application.status.value} by 5G-10G-1."],
        )

    def _review_transition_payload(self, review_decision, *, allow_initial: bool = False, opportunity=None):
        """``opportunity``: the Quick review activity; its answer applies only to the exact review
        opportunity it was issued for (re-checked on every CAS retry, which reloads the state)."""
        state = self.review_scheduler.review_states.get_for_user(
            user_id=review_decision.user_id,
            concept_id=review_decision.concept_id,
            review_mode=review_decision.review_mode,
        )
        if opportunity is not None and not review_opportunity_open(opportunity, state):
            return None, None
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
        if takes_no_answer(activity):
            # A25: the skip only closes an unanswered question, so a closed question has no Assessment
            # to reuse; its leftover Attempt (stored by the pre-A25 race) is never assessed. A24: nor is
            # an Attempt on an example question keyed by text (policy v1), which would be graded wrong.
            raise MasteryUpdateError("activity_closed")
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

class _Grounding:
    def __init__(self, *, concept_id: UUID, learning_object_id: UUID | None):
        self.concept_id = concept_id
        self.learning_object_id = learning_object_id


def _session_with_activity_review_provenance(session: LearningSession, activity: SessionActivity) -> LearningSession:
    session_copy = session.model_copy(deep=True)
    object.__setattr__(session_copy, "_review_activity", activity)
    return session_copy
