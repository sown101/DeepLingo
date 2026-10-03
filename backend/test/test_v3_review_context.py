from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_jwt_verifier
from app.api.routers.v3_learner import get_review_context_resolver
from app.domain.models.auth import CurrentUser
from app.domain.models.knowledge import Concept, ConceptType, LearningObject
from app.domain.models.review import (
    ReviewCandidateStatus,
    ReviewContext,
    ReviewContextResolutionReason,
    ReviewContextResolutionResult,
    ReviewContextResolutionStatus,
    ReviewMode,
    SelectedReviewCandidate,
)
from app.domain.models.v3 import SegmentRomanization, SegmentTranslation, TranscriptSegment, Video, VideoTranscript
from app.domain.services.review_context import REVIEW_CONTEXT_RESOLUTION_VERSION, ReviewContextResolutionError, ReviewContextResolver
from app.domain.services.review_selection import REVIEW_SELECTION_POLICY_VERSION
from app.main import app


USER_A = UUID("11111111-1111-1111-1111-111111111111")
USER_B = UUID("22222222-2222-2222-2222-222222222222")
CONCEPT_ID = UUID("33333333-3333-3333-3333-333333333333")
LO_ID = UUID("44444444-4444-4444-4444-444444444444")
LO_ID_2 = UUID("55555555-5555-5555-5555-555555555555")
SEGMENT_ID = UUID("66666666-6666-6666-6666-666666666666")
SEGMENT_ID_2 = UUID("77777777-7777-7777-7777-777777777777")
TRANSCRIPT_ID = UUID("88888888-8888-8888-8888-888888888888")
VIDEO_ID = UUID("99999999-9999-9999-9999-999999999999")
ROMANIZATION_SYSTEM_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
NOW = datetime(2026, 9, 6, 8, 0, 0, tzinfo=UTC)
DEFAULT = object()


def current_user(user_id=USER_A):
    return CurrentUser(id=user_id, role="authenticated", claims={"app_metadata": {}})


def selected_candidate(*, user_id=USER_A, concept_id=CONCEPT_ID, review_mode=ReviewMode.TEXT_TO_MEANING, score=0.91):
    return SelectedReviewCandidate(
        candidate_id=f"{user_id}:{concept_id}:{review_mode.value}",
        concept_id=concept_id,
        review_mode=review_mode,
        review_state_id=uuid4(),
        candidate_status=ReviewCandidateStatus.DUE,
        score=score,
        rank_position=1,
        selection_position=1,
        selection_reason="test",
        scoring_policy_version="review-scoring-v1",
        selection_policy_version=REVIEW_SELECTION_POLICY_VERSION,
    )


def concept(*, language_code="en", concept_id=CONCEPT_ID):
    return Concept(
        id=concept_id,
        language_code=language_code,
        type=ConceptType.PHRASAL_VERB,
        canonical_text="put off",
        normalized_text="put off",
        sense_key="to delay doing something",
    )


def learning_object(*, learning_object_id=LO_ID, concept_id=CONCEPT_ID, segment_id=SEGMENT_ID, **overrides):
    data = {
        "id": learning_object_id,
        "concept_id": concept_id,
        "video_id": VIDEO_ID,
        "transcript_segment_id": segment_id,
        "occurrence_index": 1,
        "evidence_text": "I kept putting it off.",
        "previous_context": "I had homework.",
        "next_context": "Then I rushed.",
        "start_ms": 1000,
        "end_ms": 3000,
        "learning_value_score": 0.7,
        "difficulty_score": 0.4,
        "ai_confidence": 0.8,
        "extraction_status": "verified",
    }
    data.update(overrides)
    return LearningObject(**data)


def segment(*, segment_id=SEGMENT_ID, text="I kept putting it off."):
    return TranscriptSegment(
        id=segment_id,
        transcript_id=TRANSCRIPT_ID,
        sequence_number=3,
        start_ms=1000,
        end_ms=3000,
        text=text,
    )


def transcript(*, language_code="en", video_id=VIDEO_ID):
    return VideoTranscript(id=TRANSCRIPT_ID, video_id=video_id, language_code=language_code, is_original=True)


def video(**overrides):
    data = {
        "id": VIDEO_ID,
        "source": "youtube",
        "external_video_id": "yt-123",
        "original_language_code": "en",
        "title": "Trusted source",
        "metadata": {"watch_url": "https://www.youtube.com/watch?v=yt-123"},
    }
    data.update(overrides)
    return Video(**data)


class FakeSelection:
    def __init__(self, selected=None):
        self.selected = selected or [selected_candidate()]
        self.calls = []

    def select_for_user(self, current_user_arg, request=None, *, now=None):
        self.calls.append((current_user_arg.id, request, now))
        return type(
            "Selection",
            (),
            {
                "selected": self.selected,
                "count": len(self.selected),
                "selection_policy_version": REVIEW_SELECTION_POLICY_VERSION,
            },
        )()


class FakeConcepts:
    def __init__(self, row=DEFAULT):
        self.row = row if row is not DEFAULT else concept()
        self.upserts = 0

    def get_by_id(self, concept_id):
        return self.row if self.row and self.row.id == concept_id else None

    def upsert_by_normalized(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewContextResolver must not mutate Concept")


class FakeLearningObjects:
    def __init__(self, rows=None):
        self.rows = list(rows if rows is not None else [learning_object()])
        self.upserts = 0

    def list_for_concept(self, concept_id):
        return [row for row in self.rows if row.concept_id == concept_id]

    def get_by_id(self, *_args, **_kwargs):
        raise AssertionError("ReviewContextResolver should resolve from list_for_concept")

    def update_enrichment(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewContextResolver must not mutate LearningObject")


class FakeSegments:
    def __init__(self, rows=None):
        self.rows = list(rows if rows is not None else [segment()])
        self.upserts = 0

    def get_by_id(self, segment_id):
        return next((row for row in self.rows if row.id == segment_id), None)

    def upsert_many(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewContextResolver must not mutate TranscriptSegment")


class FakeTranscripts:
    def __init__(self, row=DEFAULT):
        self.row = row if row is not DEFAULT else transcript()

    def get_by_id(self, transcript_id):
        return self.row if self.row and self.row.id == transcript_id else None


class FakeVideos:
    def __init__(self, row=DEFAULT):
        self.row = row if row is not DEFAULT else video()

    def get_by_id(self, video_id):
        return self.row if self.row and self.row.id == video_id else None


class FakeTranslations:
    def __init__(self, row=DEFAULT):
        self.row = row if row is not DEFAULT else SegmentTranslation(
            transcript_segment_id=SEGMENT_ID,
            language_code="en",
            text="I kept putting it off.",
            source="caption_track",
        )
        self.upserts = 0

    def get_by_segment_language(self, transcript_segment_id, language_code):
        if self.row and self.row.transcript_segment_id == transcript_segment_id and self.row.language_code == language_code:
            return self.row
        return None

    def upsert_many(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewContextResolver must not write translations")


class FakeRomanizations:
    def __init__(self, rows=None):
        self.rows = list(rows if rows is not None else [
            SegmentRomanization(
                transcript_segment_id=SEGMENT_ID,
                romanization_system_id=ROMANIZATION_SYSTEM_ID,
                text="I kept putting it off.",
                source="hybrid",
            )
        ])
        self.upserts = 0

    def list_for_segment(self, transcript_segment_id):
        return [row for row in self.rows if row.transcript_segment_id == transcript_segment_id]

    def upsert_many(self, *_args, **_kwargs):
        self.upserts += 1
        raise AssertionError("ReviewContextResolver must not write romanizations")


def make_resolver(
    *,
    selected=None,
    concept_row=DEFAULT,
    learning_objects=None,
    segments=None,
    transcript_row=DEFAULT,
    video_row=DEFAULT,
    translation_repo=None,
    romanization_repo=None,
):
    parts = {
        "selection": FakeSelection(selected),
        "concepts": FakeConcepts(concept_row),
        "learning_objects": FakeLearningObjects(learning_objects),
        "transcript_segments": FakeSegments(segments),
        "transcripts": FakeTranscripts(transcript_row),
        "videos": FakeVideos(video_row),
        "translations": translation_repo if translation_repo is not None else FakeTranslations(),
        "romanizations": romanization_repo if romanization_repo is not None else FakeRomanizations(),
    }
    return ReviewContextResolver(now=NOW, **parts), parts


def test_one_valid_learning_object_resolves_trusted_context():
    resolver, _ = make_resolver()

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.RESOLVED
    assert result.context.learning_object_id == LO_ID
    assert result.context.transcript_segment_id == SEGMENT_ID
    assert result.context.source_text == "I kept putting it off."
    assert result.context.translation == "I kept putting it off."
    assert result.context.romanizations[0]["romanization_system_id"] == str(ROMANIZATION_SYSTEM_ID)
    assert result.metadata["persistence"] == "not_applied"


def test_multiple_learning_objects_resolve_deterministically_by_policy_not_input_order():
    weaker = learning_object(learning_object_id=LO_ID, segment_id=SEGMENT_ID, learning_value_score=0.2, ai_confidence=0.9)
    stronger = learning_object(
        learning_object_id=LO_ID_2,
        segment_id=SEGMENT_ID_2,
        learning_value_score=0.9,
        ai_confidence=0.1,
    )
    first, _ = make_resolver(
        learning_objects=[weaker, stronger],
        segments=[segment(), segment(segment_id=SEGMENT_ID_2, text="I put it off again.")],
    )
    second, _ = make_resolver(
        learning_objects=[stronger, weaker],
        segments=[segment(segment_id=SEGMENT_ID_2, text="I put it off again."), segment()],
    )

    result_1 = first.resolve_selected(current_user(), selected_candidate())
    result_2 = second.resolve_selected(current_user(), selected_candidate())

    assert result_1.context == result_2.context
    assert result_1.context.learning_object_id == LO_ID_2
    assert result_1.context.source_text == "I put it off again."


def test_no_learning_object_returns_unresolved():
    resolver, _ = make_resolver(learning_objects=[])

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.UNAVAILABLE
    assert result.reason == ReviewContextResolutionReason.MISSING_LEARNING_OBJECT
    assert result.context is None


def test_missing_concept_returns_unresolved():
    resolver, _ = make_resolver(concept_row=None)

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.UNAVAILABLE
    assert result.reason == ReviewContextResolutionReason.MISSING_CONCEPT
    assert result.context is None


def test_invalid_learning_object_returns_incompatible_unresolved():
    invalid = learning_object(extraction_status="rejected")
    resolver, _ = make_resolver(learning_objects=[invalid])

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.INVALID
    assert result.reason == ReviewContextResolutionReason.INCOMPATIBLE_LEARNING_OBJECT


def test_missing_source_segment_and_empty_source_text_fail_closed():
    resolver, _ = make_resolver(segments=[])
    missing_segment = resolver.resolve_selected(current_user(), selected_candidate())

    resolver, _ = make_resolver(segments=[segment(text=" ")])
    empty_text = resolver.resolve_selected(current_user(), selected_candidate())

    assert missing_segment.reason == ReviewContextResolutionReason.MISSING_SOURCE_SEGMENT
    assert empty_text.reason == ReviewContextResolutionReason.MISSING_SOURCE_TEXT


def test_optional_translation_and_romanization_missing_still_resolves():
    resolver, _ = make_resolver(
        translation_repo=FakeTranslations(row=None),
        romanization_repo=FakeRomanizations(rows=[]),
    )

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.RESOLVED
    assert result.context.translation is None
    assert result.context.romanizations == []


def test_audio_mode_resolves_with_trusted_source_audio_context():
    result = make_resolver()[0].resolve_selected(
        current_user(),
        selected_candidate(review_mode=ReviewMode.AUDIO_TO_TEXT),
    )

    assert result.status == ReviewContextResolutionStatus.RESOLVED
    assert result.context.audio_context is not None
    assert result.context.audio_context.is_available
    assert result.context.audio_context.kind.value == "source_media_window"
    assert result.context.audio_context.provider == "youtube"
    assert result.context.audio_context.external_video_id == "yt-123"
    assert result.context.audio_context.transcript_segment_id == SEGMENT_ID
    assert result.context.audio_context.start_ms == 1000
    assert result.context.audio_context.end_ms == 3000


def test_audio_mode_remains_unresolved_when_audio_context_unavailable():
    result = make_resolver(video_row=video(source="vimeo", external_video_id="vimeo-123"))[0].resolve_selected(
        current_user(),
        selected_candidate(review_mode=ReviewMode.AUDIO_TO_TEXT),
    )

    assert result.status == ReviewContextResolutionStatus.UNSUPPORTED
    assert result.reason == ReviewContextResolutionReason.MISSING_REQUIRED_AUDIO
    assert result.metadata["audio"] == "trusted_audio_context_unavailable"
    assert result.metadata["audio_reason"] == "unsupported_provider"


def test_unsupported_review_mode_fails_closed():
    result = make_resolver()[0].resolve_selected(
        current_user(),
        selected_candidate(review_mode=ReviewMode.SHADOWING_PROMPT),
    )

    assert result.status == ReviewContextResolutionStatus.UNSUPPORTED
    assert result.reason == ReviewContextResolutionReason.UNSUPPORTED_REVIEW_MODE


def test_language_mismatch_returns_invalid():
    resolver, _ = make_resolver(transcript_row=transcript(language_code="ja"))

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.INVALID
    assert result.reason == ReviewContextResolutionReason.INVALID_LANGUAGE


def test_missing_transcript_returns_unresolved():
    resolver, _ = make_resolver(transcript_row=None)

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.UNAVAILABLE
    assert result.reason == ReviewContextResolutionReason.MISSING_TRANSCRIPT


def test_video_mismatch_returns_incompatible_learning_object():
    resolver, _ = make_resolver(transcript_row=transcript(video_id=uuid4()))

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.INVALID
    assert result.reason == ReviewContextResolutionReason.INCOMPATIBLE_LEARNING_OBJECT


def test_cross_user_selected_candidate_returns_safe_error():
    resolver, _ = make_resolver()

    try:
        resolver.resolve_selected(current_user(USER_A), selected_candidate(user_id=USER_B))
        assert False, "expected ReviewContextResolutionError"
    except ReviewContextResolutionError as exc:
        assert "not found" in str(exc)


def test_resolve_for_identity_uses_server_selected_candidate_not_client_context():
    resolver, parts = make_resolver(selected=[selected_candidate(concept_id=CONCEPT_ID)])

    result = resolver.resolve_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.TEXT_TO_MEANING)

    assert result.status == ReviewContextResolutionStatus.RESOLVED
    assert parts["selection"].calls[0][0] == USER_A


def test_unselected_identity_returns_unavailable():
    resolver, _ = make_resolver(selected=[selected_candidate(concept_id=uuid4())])

    result = resolver.resolve_for_identity(current_user(), concept_id=CONCEPT_ID, review_mode=ReviewMode.TEXT_TO_MEANING)

    assert result.status == ReviewContextResolutionStatus.UNAVAILABLE
    assert result.reason == ReviewContextResolutionReason.MISSING_SELECTED_CANDIDATE


def test_review_context_is_distinct_from_candidate_learning_object_and_session_activity():
    resolver, _ = make_resolver()

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert isinstance(result.context, ReviewContext)
    assert not isinstance(result.context, SelectedReviewCandidate)
    assert not isinstance(result.context, LearningObject)


def test_dictionary_absence_does_not_fabricate_source_evidence():
    resolver, _ = make_resolver()

    result = resolver.resolve_selected(current_user(), selected_candidate())

    assert result.status == ReviewContextResolutionStatus.RESOLVED
    assert result.context.evidence_text == "I kept putting it off."
    assert "dictionary" not in result.context.metadata


def test_resolver_does_not_mutate_any_source_repository():
    resolver, parts = make_resolver()

    resolver.resolve_selected(current_user(), selected_candidate())

    assert parts["concepts"].upserts == 0
    assert parts["learning_objects"].upserts == 0
    assert parts["transcript_segments"].upserts == 0
    assert parts["translations"].upserts == 0
    assert parts["romanizations"].upserts == 0


def test_no_write_generation_assessment_session_planner_fsrs_or_legacy_dependencies():
    source = Path("app/domain/services/review_context.py").read_text()

    for forbidden in [
        ".insert(",
        ".update(",
        ".upsert(",
        ".delete(",
        "OpenAI",
        "LLM",
        "ActivityGenerator",
        "LearningSessionRepository",
        "SessionActivityRepository",
        "Attempt",
        "Assessment",
        "ReviewScheduler",
        "FSRSAdapter",
        "review_card",
        "PlannerService",
        "PlannerCandidate",
        "MasteryUpdater",
        "SkillAggregator",
        "flashcards",
        "saved_words",
        "public.",
        "neo4j",
        "mobile",
        "random",
        "shuffle",
    ]:
        assert forbidden not in source


class AuthVerifier:
    def __init__(self, user_id=USER_A):
        self.user_id = user_id

    def verify(self, token: str):
        return current_user(self.user_id)


class FakeEndpointResolver:
    def __init__(self):
        self.received_user_id = None
        self.received_concept_id = None
        self.received_review_mode = None

    def resolve_for_identity(self, current_user_arg, *, concept_id, review_mode):
        self.received_user_id = current_user_arg.id
        self.received_concept_id = concept_id
        self.received_review_mode = review_mode
        return ReviewContextResolutionResult(
            status=ReviewContextResolutionStatus.UNAVAILABLE,
            context=None,
            selected_candidate=None,
            reason=ReviewContextResolutionReason.MISSING_SELECTED_CANDIDATE,
            generated_at=NOW,
            metadata={"resolution_version": REVIEW_CONTEXT_RESOLUTION_VERSION},
        )


def test_context_endpoint_requires_authentication():
    app.dependency_overrides.clear()
    client = TestClient(app)

    response = client.get(f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/text_to_meaning/context")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_context_endpoint_uses_jwt_identity_and_ignores_context_overrides():
    app.dependency_overrides.clear()
    fake = FakeEndpointResolver()
    app.dependency_overrides[get_jwt_verifier] = lambda: AuthVerifier(USER_A)
    app.dependency_overrides[get_review_context_resolver] = lambda: fake
    client = TestClient(app)

    response = client.get(
        f"/api/v1/v3/learner/me/review-candidates/{CONCEPT_ID}/text_to_meaning/context"
        f"?user_id={USER_B}&learning_object_id={uuid4()}&transcript_segment_id={uuid4()}"
        "&source_text=hacked&translation=hacked&romanization=hacked&language_code=fr&review_mode=audio_to_text",
        headers={"Authorization": "Bearer a.b.c"},
    )

    assert response.status_code == 200
    assert fake.received_user_id == USER_A
    assert fake.received_concept_id == CONCEPT_ID
    assert fake.received_review_mode == ReviewMode.TEXT_TO_MEANING
    app.dependency_overrides.clear()
