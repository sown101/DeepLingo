import { formatClock } from "./workspaceModels";
import { summaryLines, type SessionSummary, type SummaryPart } from "./sessionSummary";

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
  const lines = summaryLines(summary);
  const next = summary.next_part;
  return (
    <section className="card session-summary" aria-labelledby="session-summary-title" role="status">
      <h2 id="session-summary-title">
        You practised {formatClock(summary.part.start_ms)}–{formatClock(summary.part.end_ms)}
      </h2>
      {lines.length > 0 ? (
        <ul className="session-summary-lines">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">Nothing practised in this session yet.</p>
      )}
      <p className="muted small">Practice only: this does not change your scores or reviews.</p>
      <div className="row">
        {next ? (
          <button type="button" className="btn primary small" onClick={() => onStudyNext(next)} disabled={busy}>
            Next: {formatClock(next.start_ms)}–{formatClock(next.end_ms)}
          </button>
        ) : (
          <span className="muted small">You reached the end of the video.</span>
        )}
        <button type="button" className="btn ghost small" onClick={onClose}>
          Close
        </button>
      </div>
    </section>
  );
}
