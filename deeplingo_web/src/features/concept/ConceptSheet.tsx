import { useQuery } from "@tanstack/react-query";
import { useModalDialog } from "../../lib/modalA11y";
import { useContainer } from "../../app/container";

// Modal Concept sheet. Semantics (shared useModalDialog): focus moves into
// the dialog on open, Tab cycles inside, Escape closes, focus returns to the
// element that opened it. The sheet never mutates learner state.
export function ConceptSheet({
  libraryItemId,
  learningObjectId,
  onClose,
}: {
  libraryItemId: string;
  learningObjectId: string;
  onClose: () => void;
}) {
  const { playback } = useContainer();
  const dialogRef = useModalDialog(onClose);

  const conceptQuery = useQuery({
    queryKey: ["concept", libraryItemId, learningObjectId],
    queryFn: () => playback.getConcept(libraryItemId, learningObjectId),
    retry: false,
  });

  return (
    <div className="dialog-backdrop">
      <div
        ref={dialogRef}
        className="card dialog concept-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="concept-sheet-title"
        tabIndex={-1}
      >
        <div className="row between">
          <h2 id="concept-sheet-title">Concept</h2>
          <button type="button" className="btn ghost" onClick={onClose} aria-label="Close">
            Close
          </button>
        </div>

        {conceptQuery.isLoading ? <p role="status">Loading concept…</p> : null}

        {conceptQuery.isError ? (
          <div>
            <p className="error" role="alert">
              This concept could not be loaded. Please try again.
            </p>
            <button type="button" className="btn secondary" onClick={() => conceptQuery.refetch()}>
              Retry
            </button>
          </div>
        ) : null}

        {conceptQuery.data ? (
          <dl className="concept-details">
            <dt>Expression</dt>
            <dd className="expression">{conceptQuery.data.expression}</dd>
            <dt>Meaning in context</dt>
            <dd>{conceptQuery.data.contextual_meaning}</dd>
            <dt>Source sentence</dt>
            <dd className="muted">{conceptQuery.data.source_segment_text}</dd>
            {conceptQuery.data.explanation ? (
              <>
                <dt>Explanation</dt>
                <dd>{conceptQuery.data.explanation}</dd>
              </>
            ) : null}
          </dl>
        ) : null}
      </div>
    </div>
  );
}
