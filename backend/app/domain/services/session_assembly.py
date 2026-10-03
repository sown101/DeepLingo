from app.domain.models.auth import CurrentUser
from app.domain.models.learner import LearningSession, SessionActivity
from app.domain.models.planner import CandidateSequencingEvaluation, PlannerRequest, SessionAssemblyResult
from app.repositories.v3.learning_sessions import LearningSessionRepository
from app.repositories.v3.session_activities import SessionActivityRepository


ASSEMBLY_VERSION = "v1"


class SessionAssemblyError(ValueError):
    pass


class SessionAssembler:
    def __init__(
        self,
        *,
        sessions: LearningSessionRepository,
        activities: SessionActivityRepository,
    ):
        self.sessions = sessions
        self.activities = activities

    def assemble(
        self,
        *,
        current_user: CurrentUser,
        request: PlannerRequest,
        ordering: CandidateSequencingEvaluation,
    ) -> SessionAssemblyResult:
        if ordering.user_id != current_user.id:
            raise SessionAssemblyError("Ordered planner output does not belong to the authenticated user")
        if not ordering.ordered_candidates:
            raise SessionAssemblyError("Cannot assemble a learning session with no ordered candidates")
        _validate_positions(ordering)
        session = self._create_session(current_user=current_user, request=request, ordering=ordering)
        try:
            activities = self._create_activities(session=session, ordering=ordering)
        except Exception as exc:
            cleanup_status = "not_attempted"
            try:
                self.sessions.delete_for_user(session_id=session.id, user_id=current_user.id)
                cleanup_status = "session_delete_attempted"
            except Exception as cleanup_exc:
                cleanup_status = f"session_delete_failed: {cleanup_exc}"
            raise SessionAssemblyError(
                "Session activity persistence failed; current Supabase REST repository path is not atomic. "
                f"Cleanup status: {cleanup_status}."
            ) from exc
        if len(activities) != len(ordering.ordered_candidates):
            self.sessions.delete_for_user(session_id=session.id, user_id=current_user.id)
            raise SessionAssemblyError("Session activity persistence returned an unexpected activity count")
        return SessionAssemblyResult(
            user_id=current_user.id,
            session=session,
            activities=activities,
            metadata={
                "round": "5F",
                "assembly": "persisted",
                "assembly_version": ASSEMBLY_VERSION,
                "ordered_count": len(ordering.ordered_candidates),
                "activity_count": len(activities),
                "membership": "preserved_from_5e_ordering",
                "order": "preserved_from_5e_sequence_position",
                "transaction": "not_available_with_current_supabase_rest_repositories",
                "atomicity": "not_guaranteed",
                "idempotency": "not_supported_by_current_schema",
                "exercise_generation": "not_applied",
            },
        )

    def _create_session(
        self,
        *,
        current_user: CurrentUser,
        request: PlannerRequest,
        ordering: CandidateSequencingEvaluation,
    ) -> LearningSession:
        payload = {
            "user_id": str(current_user.id),
            "language_code": ordering.target_language_code,
            "type": request.constraints.session_type.value,
            "status": "planned",
            "goal": {
                "planning_goal": request.goal.value,
                "planner_round": "5F",
                "assembly_version": ASSEMBLY_VERSION,
                "time_budget_seconds": request.constraints.time_budget_seconds,
                "max_activities": request.constraints.max_activities,
                "ordered_candidate_count": len(ordering.ordered_candidates),
                "selection_strategy": ordering.metadata.get("strategy"),
            },
            "time_budget_seconds": request.constraints.time_budget_seconds,
        }
        return self.sessions.create_for_user(payload)

    def _create_activities(
        self,
        *,
        session: LearningSession,
        ordering: CandidateSequencingEvaluation,
    ) -> list[SessionActivity]:
        rows = []
        for ordered in ordering.ordered_candidates:
            candidate = ordered.selected_candidate.scored_candidate.candidate
            rows.append(
                {
                    "session_id": str(session.id),
                    "concept_id": str(candidate.concept_id),
                    "learning_object_id": str(candidate.learning_object_id),
                    "activity_type": candidate.activity_type.value,
                    "position": ordered.sequence_position,
                    "prompt_payload": {},
                    "expected_response_payload": None,
                    "status": "planned",
                }
            )
        return self.activities.create_many(rows)


def _validate_positions(ordering: CandidateSequencingEvaluation) -> None:
    positions = [item.sequence_position for item in ordering.ordered_candidates]
    expected = list(range(1, len(positions) + 1))
    if positions != expected:
        raise SessionAssemblyError("Ordered candidates must have contiguous sequence positions starting at 1")
