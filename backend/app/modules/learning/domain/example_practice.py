"""Deterministic "choose the meaning" activity for a saved word's example sentence (ADR-020 section 7).

The answer key is the dictionary sense of the word, never the example sentence, so the
activity is valid evidence for every example source, generated included. Nothing here calls
a model: the server picks the options and the learner only chooses one.
"""
from __future__ import annotations

import random
import unicodedata
from dataclasses import dataclass
from typing import Any
from uuid import UUID

# v2 (A24): the answer key is the option index, as the learner submits it; v1 stored the meaning text
# and every real answer was graded wrong.
EXAMPLE_PRACTICE_POLICY_VERSION = "adr020-example-practice-v2"
EXAMPLE_PRACTICE_GENERATION_VERSION = "adr020-example-meaning-choice-v2"
OPTION_COUNT = 4
MAX_OPTION_CHARS = 160


class ExamplePracticeUnavailable(ValueError):
    pass


@dataclass(frozen=True)
class MeaningChoice:
    prompt_payload: dict[str, Any]
    expected_response_payload: dict[str, Any]


def _key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".")


def clean_option(text: str) -> str:
    return " ".join(text.split())


def pick_distractors(correct: str, candidates: list[str]) -> list[str]:
    """Three different, non-empty meanings that are not the answer; in order of preference."""
    taken = {_key(correct)}
    chosen: list[str] = []
    for candidate in candidates:
        text = clean_option(candidate)
        if not text or len(text) > MAX_OPTION_CHARS or _key(text) in taken:
            continue
        taken.add(_key(text))
        chosen.append(text)
        if len(chosen) == OPTION_COUNT - 1:
            return chosen
    raise ExamplePracticeUnavailable("not_enough_distractors")


def build_meaning_choice(
    *,
    example_sentence_id: UUID,
    concept_id: UUID,
    language_code: str,
    sentence: str,
    target_form: str,
    correct_meaning: str,
    distractors: list[str],
    example_source_kind: str,
    seed: int,
) -> MeaningChoice:
    correct = clean_option(correct_meaning)
    if not correct or len(correct) > MAX_OPTION_CHARS or not sentence.strip() or not target_form.strip():
        raise ExamplePracticeUnavailable("incomplete_source")
    others = pick_distractors(correct, distractors)
    options = [correct, *others]
    random.Random(seed).shuffle(options)
    question = f"In this sentence, what does “{target_form.strip()}” mean?\n\n{sentence.strip()}"
    return MeaningChoice(
        prompt_payload={
            "activity_kind": "mcq",
            "question": question,
            "options": options,
            "_materialization": {
                "persistence_version": "adr020-example-practice-persistence-v1",
                "validation_version": "adr020-example-practice-validation-v1",
                "generation_strategy": "deterministic",
                "generation_version": EXAMPLE_PRACTICE_GENERATION_VERSION,
                "provenance": {
                    "source_example_sentence_id": str(example_sentence_id),
                    "source_concept_id": str(concept_id),
                    "example_source_kind": example_source_kind,
                    "language_code": language_code,
                },
            },
        },
        # The grading contract compares the submitted option index with this index (never text).
        expected_response_payload={"correct_option": options.index(correct)},
    )
