import { formatClock } from "./workspaceModels";
import { summaryLines, type SessionSummary, type SummaryPart } from "./sessionSummary";
import { T, useT } from "../../../i18n/i18n";

// M1 S7: what this session practised, as the server counted it, and where to go next.
export function SessionSummaryCard({
  summary,
  busy,
  onStudyNext,
  onClose,
}: {
  summary: SessionSummary;
  busy: boolean;
  onStudyNext: (part: SummaryPart) => void;
  onClose: () => void;
}) {
  const t = useT();
  const lines = summaryLines(summary, t);
  const next = summary.next_part;
  return (
    <section className="card session-summary" aria-labelledby="session-summary-title" role="status">
      <h2 id="session-summary-title">
        <T v1={formatClock(summary.part.start_ms)} v2={formatClock(summary.part.end_ms)}>{"You practised {v1}–{v2}"}</T>
      </h2>
      {lines.length > 0 ? (
        <ul className="session-summary-lines">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : (
        <p className="muted"><T>Nothing practised in this session yet.</T></p>
      )}
      <p className="muted small"><T>Practice only: this does not change your scores or reviews.</T></p>
      <div className="row">
        {next ? (
          <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" onClick={() => onStudyNext(next)} disabled={busy}>
            <T v1={formatClock(next.start_ms)} v2={formatClock(next.end_ms)}>{"Next: {v1}–{v2}"}</T>
          </button>
        ) : (
          <span className="muted small"><T>You reached the end of the video.</T></span>
        )}
        <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={onClose}>
          <T>Close</T>
        </button>
      </div>
    </section>
  );
}
