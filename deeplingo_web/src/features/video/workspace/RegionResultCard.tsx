import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../../app/container";
import { agentConversationParams } from "../../companion/agentConversationParams";
import { formatClock, type StudyRegionView } from "./workspaceModels";
import { resultLines } from "./regionResult";
import type { VideoPart } from "./videoParts";
import { T, useT } from "../../../i18n/i18n";

// The result of one study part, read back from the learner's log: it counts what was really done in this part.
export function RegionResultCard({ libraryItemId, regionId, region, nextPart, busy, onStudyNext, onClose }: {
  libraryItemId: string;
  regionId: string;
  region: StudyRegionView;
  nextPart: VideoPart | null;
  busy: boolean;
  onStudyNext: (part: VideoPart) => void;
  onClose: () => void;
}) {
  const t = useT();
  const { playback } = useContainer();
  const location = useLocation();
  const query = useQuery({
    queryKey: ["region-result", libraryItemId, regionId],
    queryFn: () => playback.getRegionResult(libraryItemId, regionId),
    retry: false, staleTime: 0, gcTime: 0,
  });
  const lines = query.data ? resultLines(query.data, t) : [];
  const talk = `/agent?${agentConversationParams(location.pathname, location.search, region.start_segment_id)}`;
  return (
    <section className="card region-result" aria-labelledby="region-result-title">
      <h2 id="region-result-title">
        <T v1={formatClock(region.start_ms)} v2={formatClock(region.end_ms)}>{"Result for {v1}–{v2}"}</T>
      </h2>
      {query.isPending ? <p role="status"><T>Adding up your practice…</T></p> : null}
      {query.isError ? (
        <div role="alert">
          <p><T>We could not load the result. Please try again.</T></p>
          <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => void query.refetch()}>
            <T>Try again</T>
          </button>
        </div>
      ) : null}
      {query.data ? (lines.length > 0 ? (
        <dl className="region-result__lines">
          {lines.map((line) => <div key={line.label}><dt>{line.label}</dt><dd>{line.value}</dd></div>)}
        </dl>
      ) : <p className="muted"><T>Nothing practised in this part yet.</T></p>) : null}
      <div className="row">
        <Link className="dl-btn dl-btn--secondary dl-btn--sm" to={talk}><T>Talk about this part with Tata</T></Link>
        {nextPart ? (
          <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" onClick={() => onStudyNext(nextPart)} disabled={busy}>
            <T v1={formatClock(nextPart.start_ms)} v2={formatClock(nextPart.end_ms)}>{"Next: {v1}–{v2}"}</T>
          </button>
        ) : <span className="muted small"><T>You reached the end of the video.</T></span>}
        <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={onClose}><T>Close</T></button>
      </div>
    </section>
  );
}
