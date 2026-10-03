"""Exact-occurrence CLOZE capability for first learning from trusted video text."""

from dataclasses import dataclass
import unicodedata

from app.domain.models.knowledge import LearningObject
from app.domain.models.v3 import TranscriptSegment


BLANK_MARKER = "______"


@dataclass(frozen=True)
class VideoClozeSpan:
    original_source_text: str
    cloze_text: str
    target_span: str
    start_codepoint: int
    end_codepoint: int


def video_cloze_span(
    learning_object: LearningObject,
    segment: TranscriptSegment,
) -> VideoClozeSpan | None:
    """Return one grounded blank, or no capability when the source is unsafe."""
    source = segment.text
    start, end = learning_object.start_codepoint, learning_object.end_codepoint
    if (segment.id is None or segment.id != learning_object.transcript_segment_id
            or start is None or end is None or not 0 <= start < end <= len(source)
            or not source.strip() or BLANK_MARKER in source):
        return None
    target = source[start:end]
    if (target != learning_object.evidence_text or not target.strip()
            or not any(character.isalnum() for character in target)
            or not any(character.isalnum() for character in source[:start] + source[end:])
            or unicodedata.combining(source[start])
            or (end < len(source) and unicodedata.combining(source[end]))):
        return None
    return VideoClozeSpan(
        original_source_text=source,
        cloze_text=source[:start] + BLANK_MARKER + source[end:],
        target_span=target,
        start_codepoint=start,
        end_codepoint=end,
    )
