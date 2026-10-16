"""Threaded application tests, not a substitute for hosted PostgreSQL proof."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest

from app.modules.learning.domain.persistence import PersistActivityRequest
from app.kernel.activity_types import ActivityType
from app.modules.learning.application.persistence import ActivityPersistenceService
from tests.learning.test_activity_generation import (
    ACTIVITY_ID,
    FakeActivities,
    current_user,
    generated_supported_activity,
    validated_activity_for,
)


class AtomicActivities(FakeActivities):
    def __init__(self, row):
        super().__init__(row)
        self.lock = Lock()

    def materialize_if_absent(self, *, user_id, activity_id, prompt_payload, expected_response_payload):
        with self.lock:
            if self.row.prompt_payload or self.row.expected_response_payload is not None:
                return self.row.model_copy(deep=True), False
            row = self.update_materialized_payload(
                activity_id=activity_id, prompt_payload=prompt_payload,
                expected_response_payload=expected_response_payload, status="active",
            )
            return row, True


@pytest.mark.parametrize("activity_type,different", [
    (ActivityType.MCQ, True), (ActivityType.MCQ, False),
    (ActivityType.WATCH, False), (ActivityType.NOTICE, False),
    (ActivityType.DICTATION, False), (ActivityType.CLOZE, False),
])
def test_concurrent_distinct_valid_candidates_return_one_canonical_winner(activity_type, different):
    generation, parts, generated = generated_supported_activity(activity_type)
    from tests.learning.test_activity_generation import valid_mcq_output, valid_cloze_output
    if activity_type == ActivityType.MCQ:
        output = valid_mcq_output(options=generated.prompt_payload["options"])
        if different:
            output.update(question="What does putting it off mean in this sentence?",
                          options=list(reversed(output["options"])), correct_option=3)
        generation.generator.provider.responses.append(output)
    elif activity_type == ActivityType.CLOZE:
        generation.generator.provider.responses.append(valid_cloze_output())
    other = generation.generate(current_user(), ACTIVITY_ID).generated_activity
    if activity_type in {ActivityType.MCQ, ActivityType.CLOZE}:
        assert generation.generator.provider.calls == 2  # Two fixture calls permitted, not one durable write each.
    candidates = [validated_activity_for(generation, item) for item in (generated, other)]
    activities = AtomicActivities(parts["activities"].row)
    generation.activities = activities
    build = generation.build_request
    barrier = Barrier(2)

    def simultaneous_snapshot(*args):
        snapshot = build(*args).model_copy(deep=True)
        barrier.wait(timeout=5)
        return snapshot

    generation.build_request = simultaneous_snapshot
    persistence = ActivityPersistenceService(generation_service=generation, activities=activities)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda item: persistence.persist(
            current_user(), ACTIVITY_ID, PersistActivityRequest(validated_activity=item),
        ), candidates))
    assert results[0].persisted_activity.prompt_payload == results[1].persisted_activity.prompt_payload
    assert results[0].persisted_activity.prompt_payload == activities.row.prompt_payload
    assert results[0].persisted_activity.expected_response_payload == results[1].persisted_activity.expected_response_payload
    assert results[0].persisted_activity.expected_response_payload == activities.row.expected_response_payload
    assert activities.materialize_calls == 1
    assert sorted(item.status.value for item in results) == ["persisted", "reused"]


def test_review_receipt_loss_and_reserved_cache_hit_do_not_regenerate():
    from tests.review.test_activity_materialization import (
        make_materialization_service,
        current_user as review_user,
        CONCEPT_ID,
    )
    from app.modules.review.domain.models import ReviewMode
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    original = parts["persistence"].persist

    def lose_after_commit(*args):
        original(*args)
        raise TimeoutError("after CAS")

    parts["persistence"].persist = lose_after_commit
    first = service.materialize_for_identity(review_user(), concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING)
    second = service.materialize_for_identity(review_user(), concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING)
    assert first.activity == second.activity
    assert parts["provider"].calls == 1
    assert parts["activities"].materialize_calls == 1


def test_review_failed_generator_reconciles_concurrent_success():
    from tests.review.test_activity_materialization import (
        make_materialization_service,
        current_user as review_user,
        CONCEPT_ID,
    )
    from app.modules.review.domain.models import ReviewMode
    service, parts = make_materialization_service(review_mode=ReviewMode.CONCEPT_TO_MEANING)
    generate = parts["generation"].generate

    def another_request_commits_then_provider_fails(user, activity_id):
        generated = generate(user, activity_id)
        validated = parts["validation"].validate(user, activity_id, generated.generated_activity)
        parts["persistence"].persist(user, activity_id,
            PersistActivityRequest(validated_activity=validated.validated_activity))
        raise TimeoutError("losing generator fails")

    parts["generation"].generate = another_request_commits_then_provider_fails
    result = service.materialize_for_identity(review_user(), concept_id=CONCEPT_ID,
        review_mode=ReviewMode.CONCEPT_TO_MEANING)
    assert result.status == "ready"
    assert result.metadata["reservation_status"] == "active"
    assert parts["activities"].materialize_calls == 1


def test_practice_failure_reconciles_only_durable_owner_checked_execution():
    from tests.learning.test_video_learning_session import make_video_service, user, SESSION
    from app.modules.learning.application.views import (
        ActivityExecution,
        ActivityExecutionResult,
        ClozeExecution,
    )
    service, _, _ = make_video_service()
    selected = service.activities.list_for_session.return_value[0]
    winner = selected.model_copy(update={"status": "active", "prompt_payload": {"cloze_text": "winner"}})
    service.activities.get_by_id.return_value = winner
    service.generation.generate.side_effect = TimeoutError("losing generation")
    execution = ActivityExecutionResult(status="ready", activity=ActivityExecution(
        session_activity_id=selected.id, activity_type=selected.activity_type,
        language_code="en", execution=ClozeExecution(cloze_text="winner"),
    ))
    service.execution.get_execution.return_value = execution
    result = service.next_activity(user(), SESSION)
    assert result.current_activity == execution
    service.persistence.persist.assert_not_called()
    service.execution.get_execution.assert_called_once_with(user(), selected.id)


def test_practice_next_uses_real_generation_validation_cas_and_cached_execution():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from uuid import uuid4
    from tests.learning.test_video_cloze import request_for
    from app.modules.learning.application.video_learning import (
        VideoLearningSessionService,
        VIDEO_LEARNING_POLICY_VERSION,
    )
    from app.modules.learning.domain.activity_builders import (
        CompositeActivityGenerator,
        DeterministicActivityGenerator,
    )
    from app.modules.learning.application.validation import ActivityValidationService
    from app.modules.learning.application.execution import ExecutionDeliveryService
    from app.modules.identity.contracts import CurrentUser
    request = request_for("She writes a paper.", "writes a paper")
    library_id = uuid4()
    request.context.session.goal.update({"session_policy_version": VIDEO_LEARNING_POLICY_VERSION,
        "library_item_id": str(library_id), "video_id": str(request.context.learning_object.video_id)})
    activities = AtomicActivities(request.context.session_activity)
    activities.list_for_session = lambda sid: [activities.row.model_copy(deep=True)]

    def build(user, activity_id):
        assert user.id == request.user_id and activity_id == request.session_activity_id
        return request.model_copy(update={"context": request.context.model_copy(update={"session_activity": activities.row})})

    ai = Mock()
    generator = CompositeActivityGenerator(deterministic=DeterministicActivityGenerator(), ai=ai)
    generation = SimpleNamespace(build_request=build, authorized_activity=lambda u, aid: build(u, aid).context.session_activity,
                                 generate=Mock(side_effect=lambda u, aid: generator.generate(build(u, aid))))
    sessions = SimpleNamespace(get_for_user=lambda **kwargs: request.context.session
        if kwargs["user_id"] == request.user_id and kwargs["session_id"] == request.context.session.id else None)
    association = SimpleNamespace(id=library_id, video_id=request.context.learning_object.video_id)
    library = SimpleNamespace(get_for_user=lambda **kwargs: association
        if kwargs["user_id"] == request.user_id and kwargs["library_item_id"] == library_id else None)
    attempts = Mock()
    attempts.list_for_activity_user.return_value = []
    service = VideoLearningSessionService(
        library=library, videos=Mock(), transcripts=Mock(), segments=Mock(), learning_objects=Mock(), concepts=Mock(),
        preferences=Mock(), planner=Mock(), sessions=sessions, activities=activities, generation=generation,
        validation=ActivityValidationService(generation_service=generation),
        persistence=ActivityPersistenceService(generation_service=generation, activities=activities),
        execution=ExecutionDeliveryService(generation_service=generation), attempts=attempts,
        assessments=Mock(), assessment_applications=Mock(),
    )
    user = CurrentUser(id=request.user_id, role="authenticated", claims={})
    first = service.next_activity(user, request.context.session.id)
    second = service.next_activity(user, request.context.session.id)
    assert first.current_activity == second.current_activity
    assert first.current_activity.activity.execution.cloze_text == "She ______."
    assert activities.materialize_calls == 1
    assert generation.generate.call_count == 1
    ai.generate.assert_not_called()


def test_after_commit_lost_receipt_retry_reuses_original_payload():
    generation, parts, generated = generated_supported_activity(ActivityType.MCQ)
    validated = validated_activity_for(generation, generated)
    activities = AtomicActivities(parts["activities"].row)
    generation.activities = activities
    persistence = ActivityPersistenceService(generation_service=generation, activities=activities)
    original = activities.materialize_if_absent

    def commit_then_lose_receipt(**kwargs):
        original(**kwargs)
        raise TimeoutError("Injected receipt loss after durable fake commit")

    activities.materialize_if_absent = commit_then_lose_receipt
    request = PersistActivityRequest(validated_activity=validated)
    with pytest.raises(TimeoutError):
        persistence.persist(current_user(), ACTIVITY_ID, request)
    winner = activities.row.model_copy(deep=True)
    # Recreate the application service, but explicitly NOT a process/DB proof.
    retry = ActivityPersistenceService(generation_service=generation, activities=activities)
    result = retry.persist(current_user(), ACTIVITY_ID, request)
    assert result.status.value == "reused"
    assert result.persisted_activity.prompt_payload == winner.prompt_payload
    assert result.persisted_activity.expected_response_payload == winner.expected_response_payload
    assert activities.materialize_calls == 1


def test_before_cas_failure_leaves_missing_then_retry_wins():
    generation, parts, generated = generated_supported_activity(ActivityType.MCQ)
    request = PersistActivityRequest(validated_activity=validated_activity_for(generation, generated))
    activities = AtomicActivities(parts["activities"].row)
    generation.activities = activities
    persistence = ActivityPersistenceService(generation_service=generation, activities=activities)
    original = activities.materialize_if_absent
    activities.materialize_if_absent = lambda **kwargs: (_ for _ in ()).throw(TimeoutError("before CAS"))
    with pytest.raises(TimeoutError):
        persistence.persist(current_user(), ACTIVITY_ID, request)
    assert activities.row.prompt_payload == {}
    assert activities.row.expected_response_payload is None
    activities.materialize_if_absent = original
    assert persistence.persist(current_user(), ACTIVITY_ID, request).status.value == "persisted"


def test_malformed_canonical_winner_fails_closed_without_overwrite():
    generation, parts, generated = generated_supported_activity(ActivityType.MCQ)
    request = PersistActivityRequest(validated_activity=validated_activity_for(generation, generated))
    parts["activities"].row = parts["activities"].row.model_copy(update={
        "status": "active", "prompt_payload": {"activity_kind": "mcq"},
    })
    from app.modules.learning.application.persistence import ActivityPersistenceError
    with pytest.raises(ActivityPersistenceError):
        ActivityPersistenceService(generation_service=generation, activities=parts["activities"]).persist(
            current_user(), ACTIVITY_ID, request,
        )
    assert parts["activities"].materialize_calls == 0


def test_rpc_receipt_uses_canonical_row_and_strict_installation_flag():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
    from tests.learning.test_activity_generation import make_activity, USER_A
    row = make_activity()
    client = Mock()
    client.schema.return_value = client
    client.rpc.return_value.execute.return_value = SimpleNamespace(data={
        "installed": False, "activity": row.model_dump(mode="json"),
    })
    result, installed = SessionActivityRepository(client).materialize_if_absent(
        user_id=USER_A, activity_id=ACTIVITY_ID, prompt_payload={"candidate": "loser"},
        expected_response_payload=None,
    )
    assert result == row and installed is False
    client.rpc.return_value.execute.return_value.data["installed"] = "false"
    with pytest.raises(ValueError):
        SessionActivityRepository(client).materialize_if_absent(
            user_id=USER_A, activity_id=ACTIVITY_ID, prompt_payload={}, expected_response_payload=None,
        )


def test_prepared_sql_has_cas_immutable_guard_and_narrow_authority():
    from pathlib import Path
    sql = Path("supabase/migrations/20261001090000_activity_materialization_cas_v6b2d.sql").read_text()
    assert "a.prompt_payload = '{}'::jsonb and a.expected_response_payload is null" in sql
    assert "new.expected_response_payload is distinct from old.expected_response_payload" in sql
    assert "return jsonb_build_object('installed', v_installed, 'activity', to_jsonb(v_activity))" in sql
    assert "from public, anon, authenticated" in sql
    assert "security definer" not in sql.lower()
    assert "set search_path = ''" in sql
    assert "v_activity.prompt_payload <> '{}'::jsonb" in sql
    assert "delete from" not in sql.lower()
    assert "alter table" not in sql.lower()  # No new state/version column or historical backfill.


def test_live_harness_refuses_without_owner_flag_before_manifest_or_network_access():
    import subprocess
    import sys
    from pathlib import Path
    import ast
    script = Path("scripts/learning/smoke_activity_materialization_cas_v6b2d.py")
    ast.parse(script.read_text())
    result = subprocess.run([sys.executable, str(script), "--manifest", "missing-private-fixture.json"],
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert "no hosted action taken" in result.stderr
    assert "FileNotFoundError" not in result.stderr
