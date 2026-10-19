"""M1 S5 Quick review questions: "choose the meaning in this sentence", built without a model.

The answer key is the word's dictionary sense (ADR-017). The sentence is a real occurrence of the word
in one of the learner's own Library videos (M1 S7b) or, when there is none, one of its ExampleSentences.
Wrong options are dictionary senses of other words in the language; senses of the same headword are
never used, so no two options can both be right for this word. The fourth option is "Không nhớ"
(I don't remember), which is graded like a wrong answer. A question without three distinct, usable
meanings is not built: a weak question is dropped rather than asked.
"""
from __future__ import annotations

import hashlib
import random
import unicodedata
from dataclasses import dataclass
from typing import Any
from uuid import UUID

QUICK_REVIEW_POLICY_VERSION = "quick_review_v1"
QUICK_REVIEW_GENERATION_VERSION = "quick-review-meaning-choice-v3"  # v2 video sentences, v3 + their segment
VIDEO_OCCURRENCE_SOURCE = "video_occurrence"
DEFAULT_BATCH = 10
MAX_BATCH = 20
DONT_KNOW = "Không nhớ"
MEANINGS_PER_QUESTION = 3
MAX_OPTION_CHARS = 160


class QuickReviewQuestionUnavailable(ValueError):
    pass


@dataclass(frozen=True)
class QuickReviewQuestion:
    prompt_payload: dict[str, Any]
    expected_response_payload: dict[str, Any]


def _key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".")


def pick_meaning_distractors(*, correct: str, headword: str, pool: list[tuple[str, str]], order_seed: str) -> list[str]:
    """Two other words' meanings: not this headword, not the answer, distinct, bounded, in a stable order."""
    own, answer = _key(headword), _key(correct)
    seen = {answer, _key(DONT_KNOW)}
    usable: list[str] = []
    for other_headword, gloss in pool:
        text = " ".join(str(gloss).split())
        if (not text or len(text) > MAX_OPTION_CHARS or _key(other_headword) == own
                or _key(text) in seen):
            continue
        seen.add(_key(text))
        usable.append(text)
    usable.sort(key=lambda text: hashlib.sha256(f"{order_seed}:{text}".encode()).hexdigest())
    if len(usable) < MEANINGS_PER_QUESTION - 1:
        raise QuickReviewQuestionUnavailable("not_enough_distractors")
    return usable[:MEANINGS_PER_QUESTION - 1]


def build_quick_review_question(
    *, concept_id: UUID, language_code: str, sentence: str, target_form: str,
    correct_meaning: str, distractors: list[str], example_source_kind: str, seed: int,
    example_sentence_id: UUID | None = None, learning_object_id: UUID | None = None,
    transcript_segment_id: UUID | None = None,
) -> QuickReviewQuestion:
    if (example_sentence_id is None) == (learning_object_id is None):
        raise ValueError("A question has exactly one source sentence")
    if (learning_object_id is None) != (transcript_segment_id is None):
        # Execution rechecks occurrence -> segment, so a video sentence names its segment too.
        raise ValueError("A video sentence names its transcript segment")
    correct = " ".join(correct_meaning.split())
    if not correct or len(correct) > MAX_OPTION_CHARS or not sentence.strip() or not target_form.strip():
        raise QuickReviewQuestionUnavailable("incomplete_source")
    if len(distractors) != MEANINGS_PER_QUESTION - 1:
        raise QuickReviewQuestionUnavailable("not_enough_distractors")
    meanings = [correct, *distractors]
    random.Random(seed).shuffle(meanings)
    options = [*meanings, DONT_KNOW]
    question = f"In this sentence, what does “{target_form.strip()}” mean?\n\n{sentence.strip()}"
    return QuickReviewQuestion(
        prompt_payload={
            "activity_kind": "mcq",
            "question": question,
            # "I don't remember" stays last so it is always in the same place.
            "options": options,
            "_materialization": {
                "persistence_version": "quick-review-persistence-v1",
                "validation_version": "quick-review-validation-v1",
                "generation_strategy": "deterministic",
                "generation_version": QUICK_REVIEW_GENERATION_VERSION,
                "provenance": {
                    **({"source_example_sentence_id": str(example_sentence_id)} if example_sentence_id
                       else {"source_learning_object_id": str(learning_object_id),
                             "source_transcript_segment_id": str(transcript_segment_id)}),
                    "source_concept_id": str(concept_id),
                    "example_source_kind": example_source_kind,
                    "language_code": language_code,
                },
            },
        },
        # The grading contract compares the submitted option index with this index (never text).
        expected_response_payload={"correct_option": options.index(correct)},
    )
