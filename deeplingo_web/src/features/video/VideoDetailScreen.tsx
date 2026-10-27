import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { LearningPreparationStatus } from "../../lib/api/dto";
import { formatClock } from "./workspace/workspaceModels";
import { VideoCoverageCard } from "../coverage/CoverageViews";

export function VideoDetailScreen() {
  const { libraryItemId = "" } = useParams();
  const { library, playback } = useContainer();

  const detailQuery = useQuery({
    queryKey: ["video-detail", libraryItemId],
    queryFn: () => library.getVideo(libraryItemId),
    enabled: libraryItemId.length > 0,
    retry: false,
  });

  // The resume point; a missing or failed read just leaves the plain Watch action.
  const workspaceQuery = useQuery({
    queryKey: ["video-workspace", libraryItemId],
    queryFn: () => playback.getWorkspace(libraryItemId),
    enabled: libraryItemId.length > 0 && detailQuery.data?.processing_status === "ready",
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const resumeMs = workspaceQuery.data?.position_ms ?? 0;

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

  const ready = video.learning_status === "ready";

  return (
    <section className="stack video-detail">
      <Link className="back-link" to="/library">
        Back to Library
      </Link>

      <div className="detail-layout">
        <Link
          className="detail-hero-link"
          to={`/library/videos/${libraryItemId}/watch`}
          aria-hidden="true"
          tabIndex={-1}
        >
          {video.thumbnail_url ? (
            <img className="detail-hero" src={video.thumbnail_url} alt="" />
          ) : (
            <span className="detail-hero placeholder" />
          )}
          <span className="detail-play" />
        </Link>

        <div className="detail-side">
          <div className="detail-status">
            <LearningStatusLine status={video.learning_status} />
          </div>
          <h1>{video.title}</h1>
          <p className="muted">
            {video.language_code}
            {video.duration_ms && video.duration_ms > 0
              ? ` · ${Math.floor(video.duration_ms / 60000)} min`
              : ""}
          </p>

          <div className="action-list">
            <Link className="action-card" to={`/library/videos/${libraryItemId}/learn`}>
              <span className="action-text"><strong>Learn from this video</strong>
                <span>Choose words, practise speaking and see your word progress</span></span>
            </Link>
            <Link className="action-card primary" aria-describedby={`${libraryItemId}-watch-desc`} to={`/library/videos/${libraryItemId}/watch`}>
              <span className="action-icon watch" aria-hidden="true" />
              <span className="action-text">
                <strong>{resumeMs > 0 ? `Continue ${formatClock(resumeMs)}` : "Watch"}</strong>
                <span id={`${libraryItemId}-watch-desc`} aria-hidden="true">
                  {resumeMs > 0 ? "Pick up where you left off" : "With an interactive transcript"}
                </span>
              </span>
            </Link>
            {/* M1 Q1: no new video Practice (Cloze/Dictation) sessions from web; words go to Quick review. */}
            <Link className="action-card" aria-describedby={`${libraryItemId}-dictation-desc`} to={`/library/videos/${libraryItemId}/watch?mode=dictation`}>
              <span className="action-icon dictation" aria-hidden="true" />
              <span className="action-text">
                <strong>Dictation</strong>
                <span id={`${libraryItemId}-dictation-desc`} aria-hidden="true">Listen to each sentence and write it</span>
              </span>
            </Link>
            <Link className="action-card" aria-describedby={`${libraryItemId}-shadowing-desc`} to={`/library/videos/${libraryItemId}/watch?mode=shadowing`}>
              <span className="action-icon shadowing" aria-hidden="true" />
              <span className="action-text">
                <strong>Shadowing</strong>
                <span id={`${libraryItemId}-shadowing-desc`} aria-hidden="true">Repeat sentences after the video</span>
              </span>
            </Link>
            {ready ? (
              <Link className="action-card" to={`/companion/speak?entry=video&item=${libraryItemId}`}>
                <span className="action-icon talk" aria-hidden="true" />
                <span className="action-text"><strong>Speak with chosen words</strong>
                  <span>Choose your words and discuss this video with your companion</span></span>
              </Link>
            ) : null}
            {ready ? (
              <Link className="action-card" aria-describedby={`${libraryItemId}-talk-desc`} to={`/companion?entry=video&item=${libraryItemId}`}>
                <span className="action-icon talk" aria-hidden="true" />
                <span className="action-text">
                  <strong>Talk about it</strong>
                  <span id={`${libraryItemId}-talk-desc`} aria-hidden="true">A short voice chat with your companion</span>
                </span>
              </Link>
            ) : null}
          </div>
        </div>
      </div>

      {video.processing_status === "ready" ? <VideoCoverageCard libraryItemId={libraryItemId} /> : null}

      {video.description ? <p className="muted detail-description">{video.description}</p> : null}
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
