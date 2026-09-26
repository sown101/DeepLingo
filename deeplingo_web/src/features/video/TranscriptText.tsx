import { useMemo } from "react";
import { partitionText } from "../../lib/unicode/codePoints";
import type { LearningObjectOccurrenceView } from "../../lib/api/dto";

// Renders segment text with trusted occurrence emphasis. Boundaries are
// Unicode CODE POINT indexes converted to UTF-16 offsets; overlapping
// occurrences are never silently collapsed — a tap on a piece covered by
// multiple occurrences receives every covering LearningObject ID.
export function TranscriptText({
  text,
  occurrences,
  onOccurrenceTap,
}: {
  text: string;
  occurrences: LearningObjectOccurrenceView[];
  onOccurrenceTap: (learningObjectIds: string[]) => void;
}) {
  const pieces = useMemo(
    () =>
      partitionText(
        text,
        occurrences.map((o) => ({
          start: o.start_codepoint,
          end: o.end_codepoint,
          value: o.learning_object_id,
        })),
      ),
    [text, occurrences],
  );

  if (occurrences.length === 0) return <p className="segment-text">{text}</p>;

  return (
    <p className="segment-text">
      {pieces.map((piece, index) =>
        piece.covering.length === 0 ? (
          <span key={index}>{piece.text}</span>
        ) : (
          <span
            key={index}
            className="occurrence"
            role="button"
            tabIndex={0}
            onClick={(e) => {
              e.stopPropagation();
              onOccurrenceTap(piece.covering);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                e.stopPropagation();
                onOccurrenceTap(piece.covering);
              }
            }}
          >
            {piece.text}
          </span>
        ),
      )}
    </p>
  );
}
