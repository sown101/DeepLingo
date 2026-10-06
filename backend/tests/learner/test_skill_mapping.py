from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.modules.content.domain.knowledge import Concept, ConceptType
from app.kernel.activity_types import ActivityType
from app.modules.assessment.domain.models import Evidence
from app.modules.learning.domain.session import SessionActivity
from app.modules.learner.domain.models import (
    LearnerSkillState,
    MasteryDimension,
    SkillContribution,
    SkillType,
)
from app.modules.learner.domain.skill_mapping import EvidenceSkillMapper, SkillAggregationError
from app.modules.learner.domain.targets import skill_state_payload_after_contribution


class SkillAggregator:
    """Same load/compute/upsert sequence as MasteryEvidenceService._apply_skill_contribution."""

    def __init__(self, repository):
        self.repository = repository

    def apply(self, contribution):
        current = self.repository.get_for_user(
            user_id=contribution.user_id,
            language_code=contribution.language_code,
            skill=contribution.skill.value,
        )
        return self.repository.upsert_state(skill_state_payload_after_contribution(current, contribution))


USER_ID = UUID("11111111-1111-1111-1111-111111111111")
CONCEPT_ID = UUID("22222222-2222-2222-2222-222222222222")
ATTEMPT_ID = UUID("33333333-3333-3333-3333-333333333333")
ASSESSMENT_ID = UUID("44444444-4444-4444-4444-444444444444")
ACTIVITY_ID = UUID("55555555-5555-5555-5555-555555555555")
LEARNING_OBJECT_ID = UUID("66666666-6666-6666-6666-666666666666")


def make_evidence(
    dimension=MasteryDimension.RECOGNITION,
    *,
    score=1,
    confidence=0.6,
    concept_id=CONCEPT_ID,
):
    return Evidence(
        user_id=USER_ID,
        concept_id=concept_id,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        activity_id=ACTIVITY_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        dimension=dimension,
        score=score,
        confidence=confidence,
        weight=1,
        provenance="deterministic_test",
    )


def make_activity(activity_type=ActivityType.MCQ):
    return SessionActivity(
        id=ACTIVITY_ID,
        session_id=uuid4(),
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        activity_type=activity_type,
        position=1,
    )


def make_concept(concept_type=ConceptType.VOCABULARY, language_code="en"):
    return Concept(
        id=CONCEPT_ID,
        language_code=language_code,
        type=concept_type,
        canonical_text="put something off",
        normalized_text="put something off",
        sense_key="to delay doing something",
    )


class FakeSkillStates:
    def __init__(self):
        self.rows = {}
        self.upserts = 0

    def get_for_user(self, *, user_id, language_code, skill):
        return self.rows.get((user_id, language_code, skill))

    def upsert_state(self, data):
        self.upserts += 1
        row = LearnerSkillState(**data)
        self.rows[(row.user_id, row.language_code, row.skill.value)] = row
        return row


def test_recognition_maps_to_vocabulary_and_reading_for_text_activity():
    contributions = EvidenceSkillMapper().map(
        evidence=make_evidence(MasteryDimension.RECOGNITION),
        activity=make_activity(ActivityType.MCQ),
        concept=make_concept(),
        language_code="en",
    )

    assert [item.skill for item in contributions] == [SkillType.VOCABULARY, SkillType.READING]
    assert all(item.language_code == "en" for item in contributions)
    assert all(item.provenance.endswith(":skill_mapper") for item in contributions)


def test_listening_speaking_and_pronunciation_map_to_matching_skills():
    mapper = EvidenceSkillMapper()

    listening = mapper.map(
        evidence=make_evidence(MasteryDimension.LISTENING),
        activity=make_activity(ActivityType.DICTATION),
        concept=make_concept(),
        language_code="en",
    )
    speaking = mapper.map(
        evidence=make_evidence(MasteryDimension.SPEAKING),
        activity=make_activity(ActivityType.SPEAKING),
        concept=make_concept(),
        language_code="en",
    )
    pronunciation = mapper.map(
        evidence=make_evidence(MasteryDimension.PRONUNCIATION),
        activity=make_activity(ActivityType.SPEAKING),
        concept=make_concept(),
        language_code="en",
    )

    assert [item.skill for item in listening] == [SkillType.LISTENING]
    assert [item.skill for item in speaking] == [SkillType.SPEAKING]
    assert [item.skill for item in pronunciation] == [SkillType.PRONUNCIATION]


def test_recall_uses_concept_type_for_vocabulary_vs_grammar():
    mapper = EvidenceSkillMapper()

    vocabulary = mapper.map(
        evidence=make_evidence(MasteryDimension.RECALL),
        activity=make_activity(ActivityType.CLOZE),
        concept=make_concept(ConceptType.VOCABULARY),
        language_code="en",
    )
    grammar = mapper.map(
        evidence=make_evidence(MasteryDimension.RECALL),
        activity=make_activity(ActivityType.CLOZE),
        concept=make_concept(ConceptType.GRAMMAR),
        language_code="en",
    )

    assert [item.skill for item in vocabulary] == [SkillType.VOCABULARY]
    assert [item.skill for item in grammar] == [SkillType.GRAMMAR]


def test_unsupported_conservative_mapping_returns_no_contribution():
    contributions = EvidenceSkillMapper().map(
        evidence=make_evidence(MasteryDimension.PRODUCTION),
        activity=make_activity(ActivityType.WATCH),
        concept=make_concept(ConceptType.IDIOM),
        language_code="en",
    )

    assert contributions == []


def test_mapper_rejects_missing_trusted_language():
    with pytest.raises(SkillAggregationError):
        EvidenceSkillMapper().map(
            evidence=make_evidence(),
            activity=make_activity(),
            concept=make_concept(),
            language_code="",
        )


def test_first_contribution_creates_skill_state_and_repeated_updates_deterministically():
    repo = FakeSkillStates()
    aggregator = SkillAggregator(repo)
    contribution = SkillContribution(
        user_id=USER_ID,
        language_code="en",
        skill=SkillType.VOCABULARY,
        evidence_score=1,
        evidence_confidence=0.6,
        evidence_weight=1,
        evidence_dimension=MasteryDimension.RECOGNITION,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        concept_id=CONCEPT_ID,
        learning_object_id=LEARNING_OBJECT_ID,
        provenance="deterministic_test:skill_mapper",
    )

    first = aggregator.apply(contribution)
    second = aggregator.apply(contribution.model_copy(update={"evidence_score": 0}))

    assert first.score == 0.5
    assert second.score == 0.25
    assert second.sample_count == 2
    assert 0 <= second.confidence <= 1
    assert repo.upserts == 2


def test_language_and_skill_isolation():
    repo = FakeSkillStates()
    aggregator = SkillAggregator(repo)
    base = SkillContribution(
        user_id=USER_ID,
        language_code="en",
        skill=SkillType.VOCABULARY,
        evidence_score=1,
        evidence_confidence=0.6,
        evidence_weight=1,
        evidence_dimension=MasteryDimension.RECOGNITION,
        attempt_id=ATTEMPT_ID,
        assessment_id=ASSESSMENT_ID,
        concept_id=CONCEPT_ID,
        provenance="deterministic_test:skill_mapper",
    )

    en_vocab = aggregator.apply(base)
    ja_vocab = aggregator.apply(base.model_copy(update={"language_code": "ja"}))
    en_listening = aggregator.apply(base.model_copy(update={"skill": SkillType.LISTENING}))

    assert en_vocab.language_code == "en"
    assert ja_vocab.language_code == "ja"
    assert en_listening.skill == SkillType.LISTENING
    assert len(repo.rows) == 3


def test_contribution_validation_bounds():
    with pytest.raises(ValidationError):
        SkillContribution(
            user_id=USER_ID,
            language_code="en",
            skill=SkillType.VOCABULARY,
            evidence_score=1.2,
            evidence_confidence=0.6,
            evidence_weight=1,
            evidence_dimension=MasteryDimension.RECOGNITION,
            attempt_id=ATTEMPT_ID,
            concept_id=CONCEPT_ID,
            provenance="test",
        )
    with pytest.raises(ValidationError):
        SkillContribution(
            user_id=USER_ID,
            language_code="en",
            skill=SkillType.VOCABULARY,
            evidence_score=0.5,
            evidence_confidence=-0.1,
            evidence_weight=1,
            evidence_dimension=MasteryDimension.RECOGNITION,
            attempt_id=ATTEMPT_ID,
            concept_id=CONCEPT_ID,
            provenance="test",
        )
