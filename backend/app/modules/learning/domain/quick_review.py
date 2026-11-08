"""Stored choice and cloze questions for Quick review, built without a model.

Choice answer keys are dictionary senses; cloze keys are original written occurrences. The sentence is a real occurrence
in one of the learner's own Library videos (M1 S7b) or, when there is none, one of its ExampleSentences.
Wrong options are dictionary senses of other words in the language; senses of the same headword are
never used. Lexical filtering cannot prove that different headwords are not synonyms. The fourth choice option is "Không nhớ"
(I don't remember), which is graded like a wrong answer. A choice question without three distinct, usable
meanings is not built: a weak question is dropped rather than asked.
"""
from __future__ import annotations

import hashlib
import random
import re
import unicodedata
from dataclasses import dataclass
from typing import Any
from uuid import UUID

QUICK_REVIEW_POLICY_VERSION = "quick_review_v1"
# v2 video sentences, v3 + their segment, v4 support-language meanings, two forms, context
QUICK_REVIEW_GENERATION_VERSION = "quick-review-meaning-choice-v5"
MEANING_FORM = "meaning"  # "choose the meaning": the word alone, when it has no usable sentence
MEANING_IN_SENTENCE_FORM = "meaning_in_sentence"
CLOZE_IN_SENTENCE_FORM = "cloze_in_sentence"
# Two meanings sharing this share of their words are too close to be told apart.
MAX_MEANING_OVERLAP = 0.5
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


def build_quick_review_cloze(
    *, concept_id: UUID, language_code: str, sentence: str | None, target_form: str,
    correct_meaning: str, example_source_kind: str | None,
    example_sentence_id: UUID | None = None, learning_object_id: UUID | None = None,
    transcript_segment_id: UUID | None = None,
) -> QuickReviewQuestion:
    """One unambiguous stored occurrence, with its original written form as the private key."""
    if (not sentence or not sentence.strip() or not target_form.strip() or not correct_meaning.strip()
            or "______" in sentence
            or (example_sentence_id is None) == (learning_object_id is None)
            or (learning_object_id is None) != (transcript_segment_id is None)):
        raise QuickReviewQuestionUnavailable("incomplete_cloze_source")
    pattern = re.escape(target_form.strip())
    if language_code.split("-")[0].casefold() == "en":
        pattern = rf"(?<!\w){pattern}(?!\w)"
    matches = list(re.finditer(pattern, sentence, re.IGNORECASE))
    if len(matches) != 1:
        raise QuickReviewQuestionUnavailable("ambiguous_cloze_span")
    match = matches[0]
    if (unicodedata.combining(sentence[match.start()])
            or (match.end() < len(sentence) and unicodedata.combining(sentence[match.end()]))):
        raise QuickReviewQuestionUnavailable("unsafe_cloze_boundary")
    answer = match.group()
    if language_code.split("-")[0].casefold() == "zh" and not all(
        char.isspace() or unicodedata.name(char, "").startswith(
            ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")) for char in answer
    ):
        raise QuickReviewQuestionUnavailable("cloze_requires_hanzi")
    masked = sentence[:match.start()] + "______" + sentence[match.end():]
    if not any(char.isalnum() for char in sentence[:match.start()] + sentence[match.end():]):
        raise QuickReviewQuestionUnavailable("cloze_missing_context")
    source = ({"source_example_sentence_id": str(example_sentence_id)} if example_sentence_id else {
        "source_learning_object_id": str(learning_object_id),
        "source_transcript_segment_id": str(transcript_segment_id),
    })
    return QuickReviewQuestion(
        prompt_payload={
            "activity_kind": "cloze", "cloze_text": f"Gợi ý: {correct_meaning.strip()}\n\n{masked}",
            "_materialization": {
                "persistence_version": "quick-review-persistence-v1",
                "validation_version": "quick-review-cloze-validation-v1",
                "generation_strategy": "deterministic",
                "generation_version": "quick-review-cloze-v1",
                "provenance": {**source, "question_form": CLOZE_IN_SENTENCE_FORM,
                               "source_concept_id": str(concept_id), "language_code": language_code,
                               "example_source_kind": example_source_kind},
            },
        },
        expected_response_payload={"answer": answer},
    )


def _key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".")


def _words(text: str) -> set[str]:
    return {word for word in _key(text).replace(",", " ").replace(";", " ").split() if word}


def _too_close(a: str, b: str) -> bool:
    """Equal, one inside the other, or mostly the same words: could both be right."""
    key_a, key_b = _key(a), _key(b)
    if not key_a or not key_b or key_a in key_b or key_b in key_a:
        return True
    words_a, words_b = _words(a), _words(b)
    if words_a and words_b and len(words_a & words_b) / len(words_a | words_b) >= MAX_MEANING_OVERLAP:
        return True
    # A list of gloss alternatives must not hide a shared meaning behind extra words.
    # Keep multiword alternatives intact (Vietnamese syllables are not separate meanings).
    for part_a in re.split(r"[,;，；/]", key_a):
        for part_b in re.split(r"[,;，；/]", key_b):
            part_a, part_b = part_a.strip(), part_b.strip()
            if not part_a or not part_b:
                continue
            if part_a == part_b:
                return True
            words_a, words_b = _words(part_a), _words(part_b)
            if words_a and words_b and len(words_a & words_b) / len(words_a | words_b) >= MAX_MEANING_OVERLAP:
                return True
    return False


# Dictionaries quote old literature; a learner should not meet Shakespeare's spelling in a review card.
MAX_DICTIONARY_EXAMPLE_CHARS = 120
_ARCHAIC_WORDS = {"thou", "thee", "thy", "thine", "hath", "doth", "ye", "whilst", "wherefore"}


def plain_dictionary_example(text: str) -> bool:
    """False for a dictionary example that reads like an old quotation (verse line breaks, long s, archaic words)."""
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    return len(text) <= MAX_DICTIONARY_EXAMPLE_CHARS and "/" not in text and "\u017f" not in text \
        and not (words & _ARCHAIC_WORDS)


def usable_distractor_meaning(meaning: str, support_language: str) -> bool:
    """A Vietnamese option written only in plain ASCII is most likely an English word left untranslated."""
    return support_language != "vi" or not meaning.isascii()


def pick_meaning_distractors(*, correct: str, headword: str, pool: list[tuple], order_seed: str,
                             part_of_speech: str | None = None) -> list[str]:
    """Two other words' meanings in the answer's language: never this headword, never close to the
    answer or to each other, same part of speech first, in a stable order. `pool` rows are
    (headword, meaning) or (headword, meaning, part_of_speech)."""
    own = _key(headword)
    pos = _key(part_of_speech or "")
    candidates: list[tuple[str, str]] = []
    for row in pool:
        other_headword, gloss = row[0], row[1]
        other_pos = _key(row[2] or "") if len(row) > 2 else ""
        text = " ".join(str(gloss).split())
        if not text or len(text) > MAX_OPTION_CHARS or _key(other_headword) == own or _too_close(text, correct) \
                or _too_close(text, DONT_KNOW):
            continue
        candidates.append((text, other_pos))
    candidates.sort(key=lambda item: (0 if pos and item[1] == pos else 1,
                                      hashlib.sha256(f"{order_seed}:{item[0]}".encode()).hexdigest()))
    chosen: list[str] = []
    for text, _ in candidates:
        if all(not _too_close(text, other) for other in chosen):
            chosen.append(text)
        if len(chosen) == MEANINGS_PER_QUESTION - 1:
            return chosen
    raise QuickReviewQuestionUnavailable("not_enough_distractors")


def build_quick_review_question(
    *, concept_id: UUID, language_code: str, sentence: str | None, target_form: str,
    correct_meaning: str, distractors: list[str], example_source_kind: str | None, seed: int,
    example_sentence_id: UUID | None = None, learning_object_id: UUID | None = None,
    transcript_segment_id: UUID | None = None, context: dict[str, Any] | None = None,
) -> QuickReviewQuestion:
    """"Choose the meaning in the sentence" with exactly one source sentence, or "choose the meaning"
    of the word alone when there is no sentence (no source at all). `context` tells the client where
    the sentence can be seen again; it never carries the answer."""
    form = MEANING_FORM if sentence is None else MEANING_IN_SENTENCE_FORM
    if form == MEANING_FORM and (example_sentence_id or learning_object_id or transcript_segment_id):
        raise ValueError("A question without a sentence has no source sentence")
    if form == MEANING_IN_SENTENCE_FORM and (example_sentence_id is None) == (learning_object_id is None):
        raise ValueError("A question has exactly one source sentence")
    if (learning_object_id is None) != (transcript_segment_id is None):
        # Execution rechecks occurrence -> segment, so a video sentence names its segment too.
        raise ValueError("A video sentence names its transcript segment")
    correct = " ".join(correct_meaning.split())
    if (not correct or len(correct) > MAX_OPTION_CHARS or not target_form.strip()
            or (sentence is not None and not sentence.strip())):
        raise QuickReviewQuestionUnavailable("incomplete_source")
    if len(distractors) != MEANINGS_PER_QUESTION - 1:
        raise QuickReviewQuestionUnavailable("not_enough_distractors")
    meanings = [correct, *distractors]
    if any(not isinstance(text, str) or not text.strip() or len(text) > MAX_OPTION_CHARS
           or _too_close(text, DONT_KNOW) for text in meanings):
        raise QuickReviewQuestionUnavailable("invalid_meaning_options")
    if any(_too_close(text, other) for i, text in enumerate(meanings) for other in meanings[i + 1:]):
        raise QuickReviewQuestionUnavailable("overlapping_meaning_options")
    random.Random(seed).shuffle(meanings)
    options = [*meanings, DONT_KNOW]
    question = (f"What does “{target_form.strip()}” mean?" if sentence is None
                else f"In this sentence, what does “{target_form.strip()}” mean?\n\n{sentence.strip()}")
    source: dict[str, str] = {}
    if example_sentence_id:
        source = {"source_example_sentence_id": str(example_sentence_id)}
    elif learning_object_id:
        source = {"source_learning_object_id": str(learning_object_id),
                  "source_transcript_segment_id": str(transcript_segment_id)}
    return QuickReviewQuestion(
        prompt_payload={
            "activity_kind": "mcq",
            "question": question,
            # "I don't remember" stays last so it is always in the same place.
            "options": options,
            **({"context": context} if context else {}),
            "_materialization": {
                "persistence_version": "quick-review-persistence-v1",
                "validation_version": "quick-review-validation-v1",
                "generation_strategy": "deterministic",
                "generation_version": QUICK_REVIEW_GENERATION_VERSION,
                "provenance": {
                    **source,
                    "question_form": form,
                    "source_concept_id": str(concept_id),
                    "example_source_kind": example_source_kind,
                    "language_code": language_code,
                },
            },
        },
        # The grading contract compares the submitted option index with this index (never text).
        expected_response_payload={"correct_option": options.index(correct)},
    )
