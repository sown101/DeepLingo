from uuid import UUID, uuid4

from app.modules.assessment.domain.application_commit import (
    AssessmentApplicationCommit,
    AssessmentApplicationStatus,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.content.contracts import LearningObject
from app.modules.assessment.domain.models import Assessment, AssessmentResult, Attempt, Evidence
from app.modules.learning.contracts import CLOSED_ACTIVITY_STATUSES, LearningSession, SessionActivity
from app.modules.learner.contracts import (
    MASTERY_SCORE_DIMENSIONS,
    EvidenceSkillMapper,
    LearnerSkillState,
    SkillAggregationError,
    SkillContribution,
    compute_mastery_target,
    compute_skill_target,
    mastery_commit_payload,
    mastery_payload_after_evidence,
    skill_commit_payload,
    skill_state_payload_after_contribution,
)
from app.modules.review.contracts import (
    ReviewUpdateContext,
    initial_review_state,
    ReviewSchedulingError,
    ReviewUpdatePolicy,
)
from app.modules.assessment.domain.evidence_policy import resolve_activity_policy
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
from app.modules.assessment.application.semantic import (
    SEMANTIC_ACTIVITY_TYPES,
    SemanticAssessmentError,
    SemanticAssessmentService,
)
from app.modules.assessment.application.ports import (
    AssessmentApplicationConflict,
    AssessmentApplicationStore,
    AssessmentStore,
    AttemptStore,
    ConceptMasteryStore,
    ConceptReader,
    LearningObjectReader,
    LearningSessionReader,
    ReviewSchedulingPort,
    SessionActivityReader,
    SkillStateStore,
    TranscriptSegmentReader,
    VideoTranscriptReader,
)
from app.platform.llm.port import LLMProvider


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
        mastery: ConceptMasteryStore,
        sessions: LearningSessionReader,
        activities: SessionActivityReader,
        learning_objects: LearningObjectReader,
        skill_states: SkillStateStore | None = None,
        concepts: ConceptReader | None = None,
        transcript_segments: TranscriptSegmentReader | None = None,
        transcripts: VideoTranscriptReader | None = None,
        semantic_provider: LLMProvider | None = None,
        review_scheduler: ReviewSchedulingPort | None = None,
        assessment_applications: AssessmentApplicationStore | None = None,
        semantic_max_retries: int | None = None,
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
        self.semantic_max_retries = semantic_max_retries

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
        if is_quick_review(learning_session) and self.assessment_applications is None:
            # The non-atomic legacy branch writes mastery; Quick review never runs there.
            raise MasteryPersistenceError("Quick review requires the atomic assessment application")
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
                current = self.mastery.get_for_user(user_id=item.user_id, concept_id=item.concept_id)
                updated_mastery = self.mastery.upsert_for_user(mastery_payload_after_evidence(current, item))
        except Exception as exc:
            raise MasteryPersistenceError(
                "Assessment was persisted but mastery update failed; assessment and mastery are not atomic with current infrastructure."
            ) from exc
        skill_states = []
        if self.skill_states is not None and self.concepts is not None:
            skill_states = [self._apply_skill_contribution(contribution) for contribution in skill_contributions]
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
        # M1 S5 quick_review_v1: the answer reaches ReviewState only; mastery and skills are not
        # read or written (M1 flows neither write nor read ConceptMastery or LearnerSkillState).
        quick_review = is_quick_review(learning_session)
        if quick_review and self.review_scheduler is None:
            raise MasteryPersistenceError("Quick review requires review scheduling")
        if quick_review:
            skill_contributions, current_mastery, updated_mastery, skill_state_pairs = [], None, None, []
        else:
            skill_contributions = self._skill_contributions(evidence=evidence, activity=activity, grounding=grounding)
            current_mastery = self.mastery.get_for_user(user_id=current_user.id, concept_id=grounding.concept_id)
            updated_mastery = compute_mastery_target(current_mastery, evidence)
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
                mastery=None if quick_review else mastery_commit_payload(current_mastery, updated_mastery),
                skill_states=[skill_commit_payload(current, target) for current, target in skill_state_pairs],
                review_transition=review_transition,
                metadata=metadata,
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

    def _apply_skill_contribution(self, contribution: SkillContribution) -> LearnerSkillState:
        current = self.skill_states.get_for_user(
            user_id=contribution.user_id,
            language_code=contribution.language_code,
            skill=contribution.skill.value,
        )
        return self.skill_states.upsert_state(skill_state_payload_after_contribution(current, contribution))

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
            target_by_key[key] = compute_skill_target(current, contribution)
        return [(current_by_key[key], target) for key, target in target_by_key.items()]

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
        if activity.status in CLOSED_ACTIVITY_STATUSES:
            # A25: the skip only closes an unanswered question, so a closed question has no Assessment
            # to reuse; its leftover Attempt (stored by the pre-A25 race) is never assessed.
            raise MasteryUpdateError("activity_closed")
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
                max_retries=self.semantic_max_retries,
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


class _Grounding:
    def __init__(self, *, concept_id: UUID, learning_object_id: UUID | None):
        self.concept_id = concept_id
        self.learning_object_id = learning_object_id


def _session_with_activity_review_provenance(session: LearningSession, activity: SessionActivity) -> LearningSession:
    session_copy = session.model_copy(deep=True)
    object.__setattr__(session_copy, "_review_activity", activity)
    return session_copy
