import { useQuery } from "@tanstack/react-query";
import { useModalDialog } from "../../lib/modalA11y";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { TranscriptSegmentView } from "../../lib/api/dto";
import { WordActions } from "../words/WordActions";

// Meaning of any word or phrase the learner tapped or selected: the server derives the
// text from the segment, finds the longest dictionary unit containing the selection and
// says whether the selection is only part of it. "Add to my words" saves that sense.
export function LookupSheet({
  libraryItemId,
  segment,
  span,
  onClose,
}: {
  libraryItemId: string;
  segment: TranscriptSegmentView;
  span: { start: number; end: number };
  onClose: () => void;
}) {
  const { playback } = useContainer();
  const dialogRef = useModalDialog(onClose);
  const lookupQuery = useQuery({
    queryKey: ["lookup", libraryItemId, segment.segment_id, span.start, span.end],
    queryFn: () => playback.lookup(libraryItemId, segment, span),
    retry: false,
    staleTime: Infinity,
  });
  const data = lookupQuery.data;
  const selected = [...segment.text].slice(span.start, span.end).join("");

  return (
    <div className="dialog-backdrop">
      <div
        ref={dialogRef}
        className="card dialog concept-sheet lookup-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="lookup-sheet-title"
        tabIndex={-1}
      >
        <div className="row between">
          <h2 id="lookup-sheet-title" className="expression">{data ? data.unit_text : selected}</h2>
          <button type="button" className="btn ghost" onClick={onClose} aria-label="Close">
            Close
          </button>
        </div>

        {lookupQuery.isLoading ? <p role="status">Looking up “{selected}”…</p> : null}

        {lookupQuery.isError ? (
          <div>
            <p className="error" role="alert">{lookupError(lookupQuery.error)}</p>
            <button type="button" className="btn secondary" onClick={() => lookupQuery.refetch()}>
              Retry
            </button>
          </div>
        ) : null}

        {data ? (
          <>
            {data.selection_is_part ? (
              <p className="lookup-part" role="note">
                “{[...segment.text].slice(data.selection_start, data.selection_end).join("")}” is part of the{" "}
                {data.unit_kind === "phrase" ? "phrase" : "word"} <strong>{data.unit_text}</strong>
                {data.headword && data.headword !== data.unit_text ? <> ({data.headword})</> : null}.
              </p>
            ) : null}
            <dl className="concept-details">
              {data.meaning ? (
                <>
                  <dt>Meaning here</dt>
                  <dd>
                    {data.meaning}
                    <span className={`meaning-provenance ${data.meaning_provenance === "translated_from_sense" ? "dictionary" : "unverified"}`}>
                      {data.meaning_provenance === "translated_from_sense"
                        ? "From the dictionary"
                        : "AI explanation, not checked against a dictionary"}
                    </span>
                  </dd>
                </>
              ) : null}
              {data.note ? (
                <>
                  <dt>How it is used</dt>
                  <dd>{data.note}</dd>
                </>
              ) : null}
              {data.dictionary_gloss && data.source ? (
                <>
                  <dt>Dictionary</dt>
                  <dd className="dictionary-sense">
                    {data.headword ? <span className="expression">{data.headword}</span> : null}
                    {data.reading ? <span className="muted"> [{data.reading}]</span> : null}
                    {data.part_of_speech ? <span className="muted"> ({data.part_of_speech})</span> : null}
                    {data.level ? <span className="level-badge"> {data.level}</span> : null}
                    <span className="dictionary-definition">{data.dictionary_gloss}</span>
                    <small className="dictionary-credit muted">
                      Source:{" "}
                      <a href={data.source.entry_url} target="_blank" rel="noopener noreferrer">{data.source.name}</a>,{" "}
                      <a href={data.source.license_url} target="_blank" rel="noopener noreferrer">{data.source.license_name}</a>
                    </small>
                  </dd>
                </>
              ) : null}
              {data.meaning_provenance === "unavailable" ? (
                <dd className="muted">No meaning is available for this right now.</dd>
              ) : null}
            </dl>
            {data.headword ? (
              <WordActions
                save={{
                  source: "lookup",
                  library_item_id: libraryItemId,
                  segment_id: segment.segment_id,
                  start_codepoint: data.selection_start,
                  end_codepoint: data.selection_end,
                  sense_id: data.sense_id,
                }}
              />
            ) : null}
          </>
        ) : null}
      </div>
    </div>
  );
}

function lookupError(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return "Too many lookups. Please wait a moment.";
  if (error instanceof ApiError && error.status === 422) return "Select a word in this sentence.";
  return "This word could not be looked up. Please try again.";
}
