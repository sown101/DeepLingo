"""Worst-case companion and region payloads, from the product's own limits, measured with the same builders.

Two sizes are measured. The plan size is what an acceptance run can produce: two learner turns, so five messages in
the history. The product maximum is what a long session can produce: MAX_HISTORY_MESSAGES messages at MAX_MESSAGE_CHARS,
and the region at its longest sentences. The guard refuses above its bound; the bound must cover the plan size without
refusing it, and the product maximum is reported so the limit of the plan is visible.
"""
from __future__ import annotations

import json

from app.modules.learning.domain.companion import MAX_HISTORY_MESSAGES, MAX_MESSAGE_CHARS, CompanionMessage, level_policy
from app.modules.content.domain.region_questions import LLMRegionQuestionSet
from scripts.platform import acceptance_payloads as payloads


def _history(language: str, count: int, chars: int) -> list[CompanionMessage]:
    text = ("中" * chars) if language == "zh" else ("word " * (chars // 5 + 1))[:chars]
    return [CompanionMessage(role="companion" if n % 2 == 0 else "learner", text=text) for n in range(count)]


def companion_with_history(language: str, count: int, chars: int) -> payloads.Measured:
    from app.modules.learning.application.companion_prompts import (
        COMPANION_SYSTEM_PROMPT,
        CompanionTurnOutput,
        build_companion_turn_prompt,
    )

    support = "en" if language == "zh" else "zh"
    prompt = build_companion_turn_prompt(
        learning_language=language, support_language=support, policy=level_policy(language), topic="a short video",
        topic_excerpt="synthetic topic excerpt", items=payloads.synthetic_items(language),
        history=_history(language, count, chars), learner_said="synthetic learner speech")
    return payloads._text_request(
        f"companion_{language}_{count}msg_{chars}chars",
        lambda p: p.generate_structured(prompt, CompanionTurnOutput, system_prompt=COMPANION_SYSTEM_PROMPT,
                                        temperature=0.5, max_tokens=1500))


def region_with_sentences(language: str, count: int, chars: int) -> payloads.Measured:
    from app.modules.content.application.prompts import build_region_questions_prompt

    text = ("中" * chars) if language == "zh" else ("word " * (chars // 5 + 1))[:chars]
    prompt = build_region_questions_prompt(source_language=language,
                                           support_language="zh" if language == "en" else "en",
                                           sentences=[(f"s{n}", text) for n in range(count)], max_questions=5)
    return payloads._text_request(
        f"region_{language}_{count}x{chars}",
        lambda p: p.generate_structured(prompt, LLMRegionQuestionSet, max_tokens=1600))


def measure_worst() -> dict:
    out = {}
    for language in ("en", "zh"):
        out[language] = {
            "companion_plan_5msg_300ch": companion_with_history(language, 5, 300),
            "companion_product_max": companion_with_history(language, MAX_HISTORY_MESSAGES, MAX_MESSAGE_CHARS),
            "region_10x300": region_with_sentences(language, 10, 300),
        }
    return out


def main() -> None:
    result = measure_worst()
    print(json.dumps({lang: {k: v.__dict__ for k, v in parts.items()} for lang, parts in result.items()},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
