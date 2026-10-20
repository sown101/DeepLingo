import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { formatClock } from "../video/workspace/workspaceModels";

// M2.2: one card that reopens the latest video where the learner left it. Secondary: while
// loading, on failure or with nothing to resume it renders nothing and Home stays usable.
export function ContinueLearningCard() {
  const { playback } = useContainer();
  const query = useQuery({
    queryKey: ["home", "continue-learning"],
    queryFn: () => playback.getContinueLearning(),
    retry: false,
  });
  const item = query.data;
  if (!item) return null;
  const detail = item.region
    ? `Part ${formatClock(item.region.start_ms)}–${formatClock(item.region.end_ms)} · ${item.region.segment_count} sentence${item.region.segment_count === 1 ? "" : "s"}`
    : `Stopped at ${formatClock(item.position_ms ?? 0)}`;

  return (
    <section className="card continue-learning-card" aria-labelledby="continue-learning-title">
      <span className="home-video-thumb continue-learning-thumb">
        {item.thumbnail_url ? <img src={item.thumbnail_url} alt="" loading="lazy" /> : null}
      </span>
      <div className="stack tight continue-learning-body">
        <h2 id="continue-learning-title">Continue learning</h2>
        <strong className="continue-learning-title">{item.title}</strong>
        <span className="muted small">{detail}</span>
      </div>
      <Link className="btn primary" to={`/library/videos/${item.library_item_id}/watch`}
        aria-label={`Resume ${item.title}`}>
        Resume
      </Link>
    </section>
  );
}
