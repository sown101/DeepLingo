"""Read-only, bounded live CLOZE stage diagnosis against naturally prepared content."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.platform.config import settings
from app.platform.supabase import supabase_service
from app.modules.learning.domain.activity import ActivityGenerationRequest, GenerationContext
from app.domain.models.knowledge import Concept, LearningObject  # noqa: E402
from app.kernel.activity_types import ActivityType
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.domain.models.v3 import TranscriptSegment, VideoTranscript  # noqa: E402
from app.modules.learning.domain.activity_builders import (
    ActivityCapabilityRegistry,
    ActivityGenerationError,
    DeterministicActivityGenerator,
)
from app.modules.learning.application.generation import (
    _ai_prompt_for_request,
    _cloze_activity_from_ai,
)
from app.modules.learning.application.validation import (
    _validate_evidence_policy,
    _validate_semantics,
    _validate_source_grounding,
    _validate_structure,
)
from app.modules.learning.application.prompts import build_activity_generation_system_prompt
from app.platform.llm.port import LLMProviderError
from app.platform.llm.openai_compatible import OpenAICompatibleLLMProvider


VIDEO_ID = "f9c4c2ee-6a4d-4354-86a3-f24b908c0d27"
SAMPLE_IDS = (
    "00b432f0-2e26-4e5d-b6d3-66acf841bbe9",  # multi-token
    "67043c01-24b4-47ca-987b-85d1628616d8",  # inflected occurrence
    "bd055abf-5067-489b-97ef-c858d7133806",  # punctuation-adjacent context
    "e93883aa-bf39-4778-b88b-26ec2538d0dd",  # short expression
)


def _one(table: str, row_id: str, model):
    rows = (supabase_service.schema("v3").table(table).select("*")
            .eq("id", row_id).limit(1).execute().data or [])
    if len(rows) != 1:
        raise RuntimeError(f"Trusted {table} row not found")
    return model.model_validate(rows[0])


def _request(learning_object: LearningObject):
    concept = _one("concepts", str(learning_object.concept_id), Concept)
    segment = _one("transcript_segments", str(learning_object.transcript_segment_id), TranscriptSegment)
    transcript = _one("video_transcripts", str(segment.transcript_id), VideoTranscript)
    if (str(learning_object.video_id) != VIDEO_ID or transcript.video_id != learning_object.video_id
            or not transcript.is_original or transcript.language_code != concept.language_code):
        raise RuntimeError("Natural source provenance mismatch")
    start, end = learning_object.start_codepoint, learning_object.end_codepoint
    if start is None or end is None or segment.text[start:end] != learning_object.evidence_text:
        raise RuntimeError("Natural source occurrence span mismatch")
    user_id, session_id, activity_id = uuid4(), uuid4(), uuid4()
    session = LearningSession(
        id=session_id, user_id=user_id, language_code=concept.language_code,
        type="practice", goal={"origin": "video_learning"},
    )
    activity = SessionActivity(
        id=activity_id, session_id=session_id, concept_id=concept.id,
        learning_object_id=learning_object.id, activity_type=ActivityType.CLOZE,
        position=1,
    )
    capability = ActivityCapabilityRegistry().resolve(ActivityType.CLOZE, video_learning=True)
    context = GenerationContext(
        user_id=user_id, session=session, session_activity=activity,
        learning_object=learning_object, concept=concept,
        transcript_segment=segment, transcript=transcript,
        evidence_policy=capability.evidence_policy,
    )
    return ActivityGenerationRequest(
        user_id=user_id, session_activity_id=activity_id, activity_type=ActivityType.CLOZE,
        language_code=concept.language_code, learning_object_id=learning_object.id,
        concept_id=concept.id, context=context, capability=capability,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", choices=("ai", "deterministic"), default="ai")
    args = parser.parse_args()
    expected_ref = os.getenv("SMOKE_EXPECTED_SUPABASE_PROJECT_REF", "")
    actual_ref = (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0]
    if (settings.ENVIRONMENT != "development" or settings.AI_PROVIDER != "openrouter"
            or not expected_ref or expected_ref != actual_ref or supabase_service is None):
        raise RuntimeError("Guarded development OpenRouter/Supabase configuration required")
    provider = (OpenAICompatibleLLMProvider(model_name=settings.AI_ACTIVITY_GENERATION_MODEL or None)
                if args.strategy == "ai" else None)
    counts = Counter()
    for index, object_id in enumerate(SAMPLE_IDS, start=1):
        request = _request(_one("learning_objects", object_id, LearningObject))
        details = {"sample": index}
        if args.strategy == "deterministic":
            try:
                generated = DeterministicActivityGenerator().generate(request).generated_activity
            except ActivityGenerationError as exc:
                details.update(stage="generation_grounding", reason=str(exc))
                generated = None
        else:
            try:
                prompt, _version, response_model = _ai_prompt_for_request(request)
                response = provider.generate_structured(
                    prompt, response_model, system_prompt=build_activity_generation_system_prompt(),
                    temperature=0.2, max_tokens=1200,
                )
            except LLMProviderError as exc:
                cause = exc.__cause__
                details.update(stage="provider", category=exc.category.value,
                               cause_type=type(cause).__name__ if cause else None)
                generated = None
            else:
                try:
                    generated = _cloze_activity_from_ai(request, response, provider, _version)
                except ActivityGenerationError as exc:
                    details.update(stage="generation_grounding", reason=str(exc))
                    generated = None
        if generated is not None:
            for stage, validator in (
                ("structure", _validate_structure),
                ("source_grounding", _validate_source_grounding),
                ("semantics", _validate_semantics),
                ("evidence_policy", _validate_evidence_policy),
            ):
                reasons = []
                validator(request, generated, reasons)
                if reasons:
                    details.update(stage=stage, reasons=reasons)
                    break
            else:
                details["stage"] = "accepted"
        counts[details["stage"]] += 1
        print("CLOZE_DIAG " + json.dumps(details, sort_keys=True), flush=True)
    print("CLOZE_DIAG_SUMMARY " + json.dumps(dict(counts), sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
