import { YourDataCard } from "../privacy/YourDataCard";
import { useQueries } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import type { LibraryVideoSummary, ReviewQueuePreview, LearnerSkillState } from "../../lib/api/dto";

export function HomeScreen() {
  const { library, review, progress } = useContainer();

  const results = useQueries({
    queries: [
      {
        queryKey: ["home", "review-queue"],
        queryFn: () => review.previewQueue(1),
      },
      {
        queryKey: ["home", "library"],
        queryFn: () => library.listVideos(),
      },
      {
        queryKey: ["home", "skills"],
        queryFn: () => progress.loadSkills(),
      },
    ],
  });

  const [reviewQuery, libraryQuery, skillsQuery] = results;
  const loading =
    reviewQuery.isLoading || libraryQuery.isLoading || skillsQuery.isLoading;
  const failed =
    reviewQuery.isError || libraryQuery.isError || skillsQuery.isError;

  const preview = reviewQuery.data as ReviewQueuePreview | undefined;
  const videos = (libraryQuery.data as LibraryVideoSummary[] | undefined) ?? [];
  const skills = (skillsQuery.data as LearnerSkillState[] | undefined) ?? [];
  const assessedSkillCount = skills.filter((s) => s.sample_count > 0).length;

  function refresh() {
    reviewQuery.refetch();
    libraryQuery.refetch();
    skillsQuery.refetch();
  }

  return (
    <section className="stack">
      <div className="page-head">
        <h1>Home</h1>
        <button type="button" className="btn ghost" onClick={refresh}>
          Refresh
        </button>
      </div>

      {loading ? <p role="status">Loading your dashboard…</p> : null}
      {failed && !loading ? (
        <ErrorCard
          message="Some of your dashboard could not be loaded."
          onRetry={refresh}
        />
      ) : null}

      <div className="card-grid">
        <div className="card">
          <h2>Continue learning</h2>
          <p className="muted">
            {videos.length === 0
              ? "Add a video to your Library to begin."
              : "Pick up from your Library. Your videos are ready whenever you are."}
          </p>
          <Link className="btn primary" to="/library">
            {videos.length === 0 ? "Open Library" : "Continue in Library"}
          </Link>
        </div>

        <div className="card">
          <h2>Review</h2>
          <p className="muted">
            {preview && preview.available_count > 0
              ? "Review is available now."
              : "No review is available right now."}
          </p>
          <Link className="btn secondary" to="/review">
            Open Review
          </Link>
        </div>

        <div className="card">
          <h2>Talk with your companion</h2>
          <p className="muted">
            A short, friendly voice conversation using words from your videos. Hints are there when you need them.
          </p>
          <Link className="btn secondary" to="/companion?entry=home">
            Start talking
          </Link>
        </div>

        <div className="card">
          <h2>Speak for one minute</h2>
          <p className="muted">
            Talk about a topic for 60 seconds. Hints pop up with words you have already learned.
          </p>
          <Link className="btn secondary" to="/speaking">
            Start speaking
          </Link>
        </div>

        <YourDataCard />

        <div className="card">
          <h2>Your progress</h2>
          <p className="muted">
            {assessedSkillCount === 0
              ? "Your practice progress will appear here after assessment."
              : `Practice evidence is available for ${assessedSkillCount} skill${assessedSkillCount === 1 ? "" : "s"}.`}
          </p>
          <Link className="btn secondary" to="/progress">
            View Progress
          </Link>
        </div>
      </div>
    </section>
  );
}

function ErrorCard({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="card error-card" role="alert">
      <p>{message}</p>
      <button type="button" className="btn secondary" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}
