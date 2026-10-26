"""Lexical safeguards, not a semantic quality certification."""
from uuid import uuid4

import pytest

from app.modules.learning.domain import quick_review as qr


@pytest.mark.parametrize("correct,ambiguous", [
    ("phát hiện, tìm hiểu thông tin mới", "phơi bày, vạch trần, phát hiện"),
    ("发现；了解新信息", "揭露；发现；揭开"),
])
def test_shared_gloss_alternative_is_not_hidden_by_other_alternatives(correct, ambiguous):
    pool = [("other", ambiguous), ("eat", "ăn cơm")]
    with pytest.raises(qr.QuickReviewQuestionUnavailable, match="not_enough_distractors"):
        qr.pick_meaning_distractors(correct=correct, headword="target", pool=pool, order_seed="quality")


@pytest.mark.parametrize("distractors", [["ngủ", "ngủ"], ["", "ăn"], [qr.DONT_KNOW, "ăn"],
                                         ["x" * 161, "ăn"], ["hoãn lại", "ăn"]])
def test_builder_itself_rejects_invalid_options_even_if_picker_is_bypassed(distractors):
    with pytest.raises(qr.QuickReviewQuestionUnavailable):
        qr.build_quick_review_question(concept_id=uuid4(), language_code="en", sentence=None,
            target_form="put off", correct_meaning="hoãn lại", distractors=distractors,
            example_source_kind=None, seed=1)


@pytest.mark.parametrize("language,target,correct", [("en", "put off", "hoãn lại"), ("zh", "推迟", "trì hoãn")])
def test_valid_support_language_questions_keep_answer_and_provenance(language, target, correct):
    cid, oid, sid = uuid4(), uuid4(), uuid4()
    question = qr.build_quick_review_question(concept_id=cid, language_code=language,
        sentence=f"source {target}", target_form=target, correct_meaning=correct,
        distractors=["ăn cơm", "ngủ trưa"], example_source_kind=qr.VIDEO_OCCURRENCE_SOURCE,
        seed=42, learning_object_id=oid, transcript_segment_id=sid)
    assert question.prompt_payload["options"][question.expected_response_payload["correct_option"]] == correct
    assert question.prompt_payload["_materialization"]["provenance"]["source_learning_object_id"] == str(oid)


def test_lexical_gate_does_not_claim_to_detect_nonlexical_synonyms():
    # The real find out / uncover pair: retained for editorial review, not auto-approved.
    assert not qr._too_close("khám phá, tìm ra thông tin", "phơi bày, vạch trần, phát hiện")
