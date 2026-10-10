from app.modules.content.domain.extraction import CandidateType


CANDIDATE_EXTRACTION_PROMPT_VERSION = "candidate_extraction_v4_verbatim_evidence"
LEARNING_OBJECT_ENRICHMENT_PROMPT_VERSION = "learning_object_enrichment_v1"
YOUTUBE_TRANSCRIPTION_PROMPT_VERSION = "youtube-transcription-v1"


def build_youtube_transcription_prompt(*, clip_seconds: float) -> str:
    """ADR-016 clip transcription prompt; timestamps are MM:SS.s relative to the clip."""
    return (
        f"This is a {clip_seconds:.0f}-second clip of the video. Transcribe ALL spoken audio in THIS CLIP "
        "verbatim in its original language, from the first word to the last; do not summarize, translate "
        "or correct. Identify the main spoken language as an ISO 639-1 code in `language`. Return "
        '`segments` as objects {"start": "MM:SS.s", "end": "MM:SS.s", "text": string} with timestamps '
        "RELATIVE TO THE START OF THE CLIP, one object per sentence or short phrase. Return an empty "
        "`segments` list if the clip has no speech."
    )


def build_candidate_extraction_prompt(
    *,
    source_language: str,
    transcript_text: str,
    max_candidates: int,
    previous_context: str | None = None,
    next_context: str | None = None,
) -> str:
    candidate_types = ", ".join(item.value for item in CandidateType)
    context_block = ""
    if previous_context:
        context_block += f"\nPrevious context, not source evidence:\n{previous_context}\n"
    if next_context:
        context_block += f"\nNext context, not source evidence:\n{next_context}\n"

    return f"""Extract potentially useful language-learning candidates from the target transcript segment.

The transcript is evidence. Extract from it; do not rewrite it.

Source language: {source_language}
Maximum candidates: {max_candidates}

Rules:
- Return only structured JSON matching the requested schema.
- Candidate types must be one of: {candidate_types}.
- Prioritize useful vocabulary, expressions, collocations, phrasal verbs, idioms, and grammar patterns.
- Avoid trivial function words, punctuation, generic proper nouns, and meaningless fragments.
  - Preserve source wording in surface_form.
  - surface_form must be an exact, case-sensitive substring of the target transcript segment.
  - If surface_form appears more than once, return a separate candidate for each intended occurrence and
    set surface_occurrence_index to its one-based order among exact matches. For a unique match, omit it.
  - Never guess offsets or identify an occurrence from previous/next context alone.
- normalized_form may be a concise canonical candidate form, but do not erase important meaning.
- sense_gloss is required. Write one concise, canonical semantic label in the source language for the
  meaning or grammatical function used in this exact context. Use the same stable wording for the same
  sense across occurrences and different wording for genuinely different senses.
- sense_gloss must describe only a meaning supported by the target transcript and supplied context.
- sense_gloss is semantic content, not an identifier; do not invent UUIDs, dictionary IDs, or opaque keys.
- sense_evidence is required. Copy the shortest exact span from the target transcript that disambiguates the
  selected sense. It must contain surface_form. Never paraphrase this evidence.
  - Copy sense_evidence character for character, keeping quotation marks, apostrophes, hyphens and other
    punctuation inside the span exactly as written in the target transcript segment.
  - Example: in "I love autumn - 'autumn' is my season", the second "autumn" has surface_occurrence_index 2
    and its sense_evidence is "'autumn' is my season", not "autumn is my season".
- Do not invent examples.
- Do not paraphrase source evidence.
- Do not create dictionary definitions.
- Do not create Concepts.
- Do not create LearningObjects.
- Do not score learner relevance, mastery, review priority, difficulty, or learning value.
- confidence is model_confidence only, a number from 0 to 1.
- Context may help interpretation, but candidates must be grounded in the target segment.
{context_block}
Target transcript segment:
{transcript_text}
"""


def build_learning_object_enrichment_prompt(
    *,
    source_language: str,
    target_language: str,
    concept_type: str,
    concept_canonical_text: str,
    concept_sense_key: str,
    evidence_text: str,
    source_segment: str,
    previous_segment: str | None = None,
    next_segment: str | None = None,
    translation: str | None = None,
    dictionary_reference: str | None = None,
) -> str:
    previous_block = f"\nPrevious segment:\n{previous_segment}\n" if previous_segment else ""
    next_block = f"\nNext segment:\n{next_segment}\n" if next_segment else ""
    translation_block = (
        f"\nExisting translation to {target_language} (trusted; do not overwrite):\n{translation}\n"
        if translation
        else f"\nNo trusted translation to {target_language} is available. Do not invent one.\n"
    )
    dictionary_block = f"\nDictionary reference:\n{dictionary_reference}\n" if dictionary_reference else ""

    return f"""Enrich one existing, source-grounded language LearningObject.

Return only JSON matching this shape:
{{
  "contextual_meaning": "concise meaning/use in this exact source context",
  "explanation": "concise learner-facing explanation grounded in this sentence",
  "difficulty": {{
    "framework": "CEFR|HSK|JLPT|TOPIK",
    "level": "supported level for the framework",
    "score": 0.0,
    "confidence": 0.0,
    "provenance": "ai"
  }},
  "learning_value": {{
    "score": 0.0,
    "confidence": 0.0,
    "rationale": "short reason"
  }},
  "confidence": 0.0
}}

Rules:
- The LearningObject identity is already set by the application. Do not produce identifiers.
- Explain what the Concept means or does in this exact context.
- The established Concept sense is authoritative. Do not switch to another sense of the same form.
- Do not modify the transcript, concept, evidence, translation, or dictionary data.
- Do not create dictionary definitions.
- Do not personalize for a learner.
- Do not discuss mastery, review, FSRS, sessions, exercises, or flashcards.
- Scores and confidence must be numbers from 0 to 1.
- Keep text concise.
- Use difficulty frameworks only when appropriate for the source language.

Source language: {source_language}
Target language: {target_language}
Concept type: {concept_type}
Concept canonical form: {concept_canonical_text}
Established Concept sense: {concept_sense_key}
LearningObject source evidence: {evidence_text}
{previous_block}
Target source segment:
{source_segment}
{next_block}
{translation_block}
{dictionary_block}
"""


def _format_lines(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values if value.strip())
