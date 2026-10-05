"""Bounded, credential-safe live qualification of one explicit OpenRouter model.

Uses the production adapter and current extraction/enrichment contracts.
No database writes, account creation, or fallback model selection occurs.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.platform.config import settings
from app.domain.models.semantic_assessment import LLMSemanticAssessment  # noqa: E402
from app.domain.models.v3 import TranscriptSegment  # noqa: E402
from app.services.ai.candidate_extraction import CandidateExtractionService  # noqa: E402
from app.services.ai.learning_object_enrichment import (  # noqa: E402
    OpenAICompatibleLearningObjectEnrichmentProvider,
)
from app.services.ai.prompts import build_learning_object_enrichment_prompt  # noqa: E402
from app.platform.llm.port import LLMProviderError
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider


SEGMENT_ID = UUID("11111111-1111-1111-1111-111111111111")
TRANSCRIPT_ID = UUID("22222222-2222-2222-2222-222222222222")
SOURCE_TEXT = "I kept putting it off for weeks."


def emit(**fields) -> None:
    print("OPENROUTER_GATE " + json.dumps(fields, sort_keys=True), flush=True)


def check(name, operation):
    started = time.monotonic()
    try:
        details = operation()
        emit(stage=name, passed=True, latency_seconds=round(time.monotonic() - started, 2), **details)
        return True
    except LLMProviderError as exc:
        emit(stage=name, passed=False, latency_seconds=round(time.monotonic() - started, 2),
             failure_category=exc.category.value)
    except Exception as exc:
        emit(stage=name, passed=False, latency_seconds=round(time.monotonic() - started, 2),
             failure_type=type(exc).__name__)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("schema", "extraction", "enrichment", "all"), default="all")
    args = parser.parse_args()
    if settings.ENVIRONMENT != "development" or settings.AI_PROVIDER != "openrouter":
        raise RuntimeError("OpenRouter qualification requires explicit development configuration")
    if not settings.AI_API_KEY or not settings.AI_MODEL_NAME or settings.AI_MODEL_NAME == "openrouter/free":
        raise RuntimeError("One explicit OpenRouter model and key are required")
    if not settings.AI_MODEL_NAME.endswith(":free"):
        raise RuntimeError("This development free-model qualification expects an explicit :free slug")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    emit(stage="config", model=settings.AI_MODEL_NAME,
         timeout_seconds=settings.AI_PROVIDER_TIMEOUT_SECONDS, key_present=True)

    def schema():
        provider = OpenAICompatibleLLMProvider(model_name=settings.AI_MODEL_NAME)
        result = provider.generate_structured(
            "Judge whether the learner meaning matches the target meaning. "
            "Learner: I delayed the task. Target: I put the task off. "
            "Give an abstract rationale and alignment without quoting either text.",
            LLMSemanticAssessment,
            system_prompt="Return only the canonical semantic assessment schema. "
                          "Do not quote learner or target text.",
            temperature=0,
            max_tokens=512,
        )
        if not isinstance(result, LLMSemanticAssessment):
            raise RuntimeError("Provider did not return the canonical assessment")
        if not 0 <= result.score <= 1 or not 0 <= result.confidence <= 1:
            raise RuntimeError("Assessment score or confidence is outside the canonical bounds")
        return {"canonical_parsed": isinstance(result, LLMSemanticAssessment),
                "verdict": result.verdict.value,
                "score_in_range": 0 <= result.score <= 1,
                "confidence_in_range": 0 <= result.confidence <= 1}

    def extraction():
        provider = OpenAICompatibleLLMProvider(model_name=settings.AI_MODEL_NAME)
        service = CandidateExtractionService(
            provider=provider, max_candidates_per_segment=2, max_retries=0,
        )
        segment = TranscriptSegment(
            id=SEGMENT_ID, transcript_id=TRANSCRIPT_ID,
            sequence_number=1, start_ms=0, end_ms=4000, text=SOURCE_TEXT,
        )
        result = service.extract_segment(segment=segment, source_language="en")
        if not result.candidates or result.errors:
            raise RuntimeError("No accepted source-grounded candidates")
        for candidate in result.candidates:
            if (not candidate.sense_gloss or not candidate.sense_evidence
                    or SOURCE_TEXT[candidate.evidence_start:candidate.evidence_end]
                    != candidate.surface_form):
                raise RuntimeError("Candidate grounding or sense evidence failed")
        if len(result.candidates) > 2:
            raise RuntimeError("Candidate extraction exceeded the configured bound")
        return {"candidate_count": len(result.candidates), "bounded": len(result.candidates) <= 2,
                "source_grounded": True, "sense_gloss": True, "sense_evidence": True}

    def enrichment():
        provider = OpenAICompatibleLearningObjectEnrichmentProvider(model_name=settings.AI_MODEL_NAME)
        prompt = build_learning_object_enrichment_prompt(
            source_language="en", target_language="vi", concept_type="phrasal_verb",
            concept_canonical_text="put something off", concept_sense_key="to delay doing something",
            evidence_text="putting it off", source_segment=SOURCE_TEXT,
            previous_segment=None, next_segment=None, translation=None, dictionary_reference=None,
        )
        result = provider.enrich(prompt)
        if not result.contextual_meaning.strip() or not result.explanation.strip():
            raise RuntimeError("Enrichment meaning or explanation is empty")
        if not 0 <= result.difficulty.score <= 1 or not 0 <= result.learning_value.score <= 1:
            raise RuntimeError("Enrichment metrics are outside the schema bounds")
        return {"contextual_meaning": True, "explanation": True,
                "difficulty_in_range": 0 <= result.difficulty.score <= 1,
                "learning_value_in_range": 0 <= result.learning_value.score <= 1}

    stages = {"schema": schema, "extraction": extraction, "enrichment": enrichment}
    selected = stages.items() if args.stage == "all" else [(args.stage, stages[args.stage])]
    outcomes = [check(name, operation) for name, operation in selected]
    return 0 if all(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
