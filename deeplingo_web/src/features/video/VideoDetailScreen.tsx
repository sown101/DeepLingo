import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { LearningPreparationStatus } from "../../lib/api/dto";

export function VideoDetailScreen() {
  const { libraryItemId = "" } = useParams();
  const { library } = useContainer();

  const detailQuery = useQuery({
    queryKey: ["video-detail", libraryItemId],
    queryFn: () => library.getVideo(libraryItemId),
    enabled: libraryItemId.length > 0,
    retry: false,
  });

  if (detailQuery.isLoading) {
    return (
      <section className="stack">
        <p role="status">Loading video…</p>
      </section>
    );
  }

  if (detailQuery.isError) {
    const status = (detailQuery.error as { status?: number } | null)?.status;
    return (
      <section className="stack">
        <div className="card error-card" role="alert">
          <h1>Video unavailable</h1>
          <p>
            {status === 404
              ? "This video is not in your Library."
              : "We could not load this video. Please try again."}
          </p>
          <div className="row">
            <button type="button" className="btn secondary" onClick={() => detailQuery.refetch()}>
              Retry
            </button>
            <Link className="btn ghost" to="/library">
              Back to Library
            </Link>
          </div>
        </div>
      </section>
    );
  }

  const video = detailQuery.data!;

  return (
    <section className="stack">
      <div className="page-head">
        <div>
          <h1>{video.title}</h1>
          <p className="muted">
            {video.language_code}
            {video.duration_ms && video.duration_ms > 0
              ? ` · ${Math.floor(video.duration_ms / 60000)} min`
              : ""}
          </p>
        </div>
        <Link className="btn ghost" to="/library">
          Back to Library
        </Link>
      </div>

      {video.thumbnail_url ? (
        <img className="detail-hero" src={video.thumbnail_url} alt="" />
      ) : null}
      {video.description ? <p className="muted">{video.description}</p> : null}

      <div className="card">
        <LearningStatusLine status={video.learning_status} />
        <div className="row">
          <Link className="btn primary" to={`/library/videos/${libraryItemId}/watch`}>
            Watch
          </Link>
          <Link className="btn secondary" to={`/library/videos/${libraryItemId}/shadowing`}>
            Shadowing
          </Link>
          {video.learning_status === "ready" ? (
            <Link className="btn secondary" to={`/library/videos/${libraryItemId}/practice`}>
              Practice
            </Link>
          ) : null}
          {video.learning_status === "ready" ? (
            <Link className="btn secondary" to={`/companion?entry=video&item=${libraryItemId}`}>
              Talk about it
            </Link>
          ) : null}
        </div>
      </div>
    </section>
  );
}

function LearningStatusLine({ status }: { status: LearningPreparationStatus }) {
  switch (status) {
    case "not_started":
    case "processing":
      return (
        <>
          <h2>Preparing learning material</h2>
          <p className="muted">
            Practice will become available when the server finishes preparing this video.
          </p>
        </>
      );
    case "ready":
      return (
        <>
          <h2>Ready for practice</h2>
          <p className="muted">Watch the video, then practice what you learned.</p>
        </>
      );
    case "no_content":
      return (
        <>
          <h2>No practice material</h2>
          <p className="muted">
            This video can be watched, but no practice material was found for it.
          </p>
        </>
      );
    case "failed":
      return (
        <>
          <h2>Preparation failed</h2>
          <p className="muted">
            Learning preparation failed for this video. You can still watch it, or retry
            preparation from the Library.
          </p>
        </>
      );
    default:
      return (
        <>
          <h2>Practice availability unknown</h2>
          <p className="muted">Practice availability is temporarily unavailable for this video.</p>
        </>
      );
  }
}
