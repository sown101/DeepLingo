"""Resolve exact, half-open Python/Unicode-codepoint source spans."""


class OccurrenceSpanError(ValueError):
    pass


def resolve_occurrence_span(
    source_text: str,
    occurrence_text: str,
    *,
    start_codepoint: int | None = None,
    end_codepoint: int | None = None,
    occurrence_ordinal: int | None = None,
) -> tuple[int, int]:
    """Return a verified span, never a normalized or guessed substring.

    An ordinal is a one-based hint among exact (including overlapping) matches.
    Explicit offsets are accepted only when the source slice matches exactly.
    """
    if not source_text or not occurrence_text:
        raise OccurrenceSpanError("Occurrence and source text must be non-empty")
    if (start_codepoint is None) != (end_codepoint is None):
        raise OccurrenceSpanError("Occurrence offsets must be supplied together")
    if occurrence_ordinal is not None and occurrence_ordinal < 1:
        raise OccurrenceSpanError("Occurrence ordinal must be positive")

    matches: list[tuple[int, int]] = []
    cursor = 0
    while True:
        start = source_text.find(occurrence_text, cursor)
        if start < 0:
            break
        matches.append((start, start + len(occurrence_text)))
        cursor = start + 1  # Preserve overlapping exact matches.

    if start_codepoint is not None:
        if not isinstance(start_codepoint, int) or not isinstance(end_codepoint, int):
            raise OccurrenceSpanError("Occurrence offsets must be integers")
        if not 0 <= start_codepoint < end_codepoint <= len(source_text):
            raise OccurrenceSpanError("Occurrence offsets are outside the source")
        selected = (start_codepoint, end_codepoint)
        if selected not in matches:
            raise OccurrenceSpanError("Occurrence offsets do not match exact source text")
        if occurrence_ordinal is not None and matches.index(selected) + 1 != occurrence_ordinal:
            raise OccurrenceSpanError("Occurrence ordinal conflicts with offsets")
        return selected

    if occurrence_ordinal is not None:
        if occurrence_ordinal > len(matches):
            raise OccurrenceSpanError("Occurrence ordinal is outside exact matches")
        return matches[occurrence_ordinal - 1]
    if len(matches) != 1:
        raise OccurrenceSpanError("Occurrence is missing or ambiguous in exact source text")
    return matches[0]
