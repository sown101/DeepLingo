from uuid import UUID

from app.modules.content.domain.knowledge import Concept, ConceptType
from app.modules.review.application.candidates import ReviewCandidateService
from app.modules.review.application.request_reads import (
    CachedConceptMasteryReader,
    CachedConceptReader,
    CachedLearnerSkillStateReader,
)
from tests.review.test_candidates import (
    CONCEPT_A,
    CONCEPT_B,
    NOW,
    USER_A,
    FakeReviewStates,
    current_user,
    review_state,
)

STATE_B = UUID("66666666-6666-6666-6666-666666666666")


def _concept(concept_id):
    return Concept(
        id=concept_id, language_code="en", type=ConceptType.VOCABULARY,
        canonical_text="defer", normalized_text="defer", sense_key="to postpone an action",
    )


class CountingConcepts:
    def __init__(self, known):
        self.known = set(known)
        self.batch_calls = []
        self.single_calls = []

    def list_by_ids(self, concept_ids):
        self.batch_calls.append(list(concept_ids))
        return [_concept(UUID(str(item))) for item in concept_ids if UUID(str(item)) in self.known]

    def get_by_id(self, concept_id):
        self.single_calls.append(concept_id)
        return _concept(concept_id) if concept_id in self.known else None


def test_candidate_listing_loads_concepts_in_one_batch_and_reuses_them():
    concepts = CountingConcepts({CONCEPT_A, CONCEPT_B})
    states = FakeReviewStates([
        review_state(concept_id=CONCEPT_A),
        review_state(concept_id=CONCEPT_B, state_id=STATE_B),
    ])
    service = ReviewCandidateService(review_states=states, concepts=CachedConceptReader(concepts), now=NOW)

    result = service.list_candidates(current_user())
    # Eligibility and scoring look the same Concepts up again in one request.
    assert service.concepts.get_by_id(CONCEPT_A).id == CONCEPT_A
    assert service.concepts.get_by_id(CONCEPT_B).id == CONCEPT_B

    assert len(result.items) == 2
    assert len(concepts.batch_calls) == 1
    assert concepts.single_calls == []


def test_missing_concepts_stay_missing_without_extra_queries():
    concepts = CountingConcepts({CONCEPT_A})
    reader = CachedConceptReader(concepts)

    reader.preload([CONCEPT_A, CONCEPT_B, CONCEPT_B])

    assert reader.get_by_id(CONCEPT_B) is None
    assert concepts.batch_calls == [[str(CONCEPT_A), str(CONCEPT_B)]]
    assert concepts.single_calls == []


class CountingMastery:
    def __init__(self):
        self.batch_calls = 0
        self.single_calls = 0

    def list_for_user_concepts(self, *, user_id, concept_ids):
        self.batch_calls += 1
        return []

    def get_for_user(self, *, user_id, concept_id):
        self.single_calls += 1
        return None


def test_mastery_preload_covers_absent_rows_and_is_scoped_to_the_user():
    mastery = CountingMastery()
    reader = CachedConceptMasteryReader(mastery)

    reader.preload(user_id=USER_A, concept_ids=[CONCEPT_A, CONCEPT_B])
    assert reader.get_for_user(user_id=USER_A, concept_id=CONCEPT_A) is None
    assert reader.get_for_user(user_id=USER_A, concept_id=CONCEPT_B) is None
    assert (mastery.batch_calls, mastery.single_calls) == (1, 0)

    other_user = UUID("77777777-7777-7777-7777-777777777777")
    reader.get_for_user(user_id=other_user, concept_id=CONCEPT_A)
    assert mastery.single_calls == 1


def test_skill_state_lookups_are_memoized_per_user_language_and_skill():
    calls = []

    class Skills:
        def get_for_user(self, *, user_id, language_code, skill):
            calls.append((user_id, language_code, skill))
            return None

    reader = CachedLearnerSkillStateReader(Skills())
    for _ in range(3):
        reader.get_for_user(user_id=USER_A, language_code="en", skill="vocabulary")
    reader.get_for_user(user_id=USER_A, language_code="en", skill="listening")

    assert calls == [(USER_A, "en", "vocabulary"), (USER_A, "en", "listening")]
