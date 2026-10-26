import { useQuery } from "@tanstack/react-query";
import { useModalDialog } from "../../lib/modalA11y";
import { useContainer } from "../../app/container";
import { WordActions } from "../words/WordActions";

// Modal Concept sheet. Semantics (shared useModalDialog): focus moves into
// the dialog on open, Tab cycles inside, Escape closes, focus returns to the
// element that opened it. The sheet never mutates learner state; "I know this" opens a
// server-graded check and "Add to my words" is only a practice-priority request.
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
            <dd>
              {conceptQuery.data.contextual_meaning}
              <span className={`meaning-provenance ${conceptQuery.data.meaning_provenance}`}>
                {conceptQuery.data.meaning_provenance === "dictionary"
                  ? "From the dictionary"
                  : "AI explanation, not checked against a dictionary"}
              </span>
            </dd>
            {conceptQuery.data.dictionary_sense ? (
              <>
                <dt>Dictionary</dt>
                <dd className="dictionary-sense">
                  <span className="expression">{conceptQuery.data.dictionary_sense.headword}</span>
                  {conceptQuery.data.dictionary_sense.reading ? (
                    <span className="muted"> [{conceptQuery.data.dictionary_sense.reading}]</span>
                  ) : null}
                  {conceptQuery.data.dictionary_sense.part_of_speech ? (
                    <span className="muted"> ({conceptQuery.data.dictionary_sense.part_of_speech})</span>
                  ) : null}
                  <span className="dictionary-definition">{conceptQuery.data.dictionary_sense.definition}</span>
                  <small className="dictionary-credit muted">
                    Source:{" "}
                    <a href={conceptQuery.data.dictionary_sense.source_url} target="_blank" rel="noopener noreferrer">
                      {conceptQuery.data.dictionary_sense.source_name}
                    </a>
                    ,{" "}
                    <a href={conceptQuery.data.dictionary_sense.license_url} target="_blank" rel="noopener noreferrer">
                      {conceptQuery.data.dictionary_sense.license_name}
                    </a>
                  </small>
                </dd>
              </>
            ) : null}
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
        {conceptQuery.data ? (
          <WordActions
            save={{ source: "occurrence", library_item_id: libraryItemId, learning_object_id: learningObjectId }}
            knownCheckPath={`/library/videos/${libraryItemId}/known-check/${learningObjectId}`}
          />
        ) : null}
      </div>
    </div>
  );
}
