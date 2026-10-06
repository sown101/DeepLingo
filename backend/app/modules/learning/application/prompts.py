ACTIVITY_GENERATION_MCQ_PROMPT_VERSION = "mcq-v1"


ACTIVITY_GENERATION_CLOZE_PROMPT_VERSION = "cloze-v1"


def build_activity_generation_system_prompt() -> str:
    return """You generate source-grounded language-learning activity payloads and return JSON only.

Do not expose chain-of-thought. Do not produce identifiers as authority. The application owns identity, source references, evidence policy, and persistence."""


def build_mcq_activity_prompt(
    *,
    source_language: str,
    target_language: str,
    concept_type: str,
    concept_canonical_text: str,
    concept_sense_key: str,
    evidence_text: str,
    source_segment: str,
    previous_context: str | None = None,
    next_context: str | None = None,
    translation: str | None = None,
    romanizations: list[str] | None = None,
) -> str:
    return f"""Create one multiple-choice question grounded in the trusted source context.

Return only JSON matching this shape:
{{
  "question": "one concise learner-facing question",
  "options": ["option A", "option B", "option C", "option D"],
  "correct_option": 0,
  "explanation": "concise explanation",
  "source_span": "the exact source text span used"
}}

Rules:
- Generate exactly one question.
- Generate exactly four options.
- correct_option must be the zero-based index of the proposed correct option.
- Base the question on the trusted LearningObject and source segment.
- Do not invent or return learning_object_id, concept_id, session_activity_id, user_id, language, score, mastery, relevance, or evidence policy.
- 5G-3 only performs structural validation; keep the output concise and auditable.

Prompt version: {ACTIVITY_GENERATION_MCQ_PROMPT_VERSION}
Source language: {source_language}
Target language: {target_language}
Concept type: {concept_type}
Concept canonical form: {concept_canonical_text}
Selected Concept sense: {concept_sense_key}
LearningObject evidence text: {evidence_text}
Previous context:
{previous_context or ""}
Target source segment:
{source_segment}
Next context:
{next_context or ""}
Trusted translation, if any:
{translation or ""}
Trusted romanizations, if any:
{_format_lines(romanizations or [])}
"""


def build_cloze_activity_prompt(
    *,
    source_language: str,
    target_language: str,
    concept_type: str,
    concept_canonical_text: str,
    concept_sense_key: str,
    evidence_text: str,
    source_segment: str,
    previous_context: str | None = None,
    next_context: str | None = None,
    translation: str | None = None,
    romanizations: list[str] | None = None,
) -> str:
    return f"""Create one cloze exercise grounded in the authoritative transcript/source.

Return only JSON matching this shape:
{{
  "original_source_text": "exact original text used",
  "cloze_text": "same text with one target span replaced by ______",
  "target_span": "exact removed target span",
  "expected_answer": "exact expected answer",
  "explanation": "optional concise explanation",
  "source_span": "the exact source text span used"
}}

Rules:
- The target span and expected answer must be traceable to the trusted source.
- Do not invent unrelated answers.
- Do not invent or return learning_object_id, concept_id, session_activity_id, user_id, language, score, mastery, relevance, or evidence policy.
- 5G-3 only performs structural validation and basic traceability checks; keep the output concise and auditable.

Prompt version: {ACTIVITY_GENERATION_CLOZE_PROMPT_VERSION}
Source language: {source_language}
Target language: {target_language}
Concept type: {concept_type}
Concept canonical form: {concept_canonical_text}
Selected Concept sense: {concept_sense_key}
LearningObject evidence text: {evidence_text}
Previous context:
{previous_context or ""}
Target source segment:
{source_segment}
Next context:
{next_context or ""}
Trusted translation, if any:
{translation or ""}
Trusted romanizations, if any:
{_format_lines(romanizations or [])}
"""
def _format_lines(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values if value.strip())
