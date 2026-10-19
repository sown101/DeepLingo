import { useQueries, useQuery } from "@tanstack/react-query";
import { ActivityHeatmap } from "../progress/ActivityHeatmap";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { StudyPlanCard } from "../plan/StudyPlanCard";
import { QuickReviewCard } from "../learningSession/QuickReviewCard";
import { REVIEW_COUNT_CAP, reviewCountText } from "../review/reviewCount";
import type { LibraryVideoSummary, ReviewQueuePreview, LearnerSkillState } from "../../lib/api/dto";

export function HomeScreen() {
  const { library, review, progress } = useContainer();

  const results = useQueries({
    queries: [
      {
        queryKey: ["home", "review-queue"],
        queryFn: () => review.previewQueue(REVIEW_COUNT_CAP),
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
  // Secondary panel: its failure never blocks the rest of Home.
  const calendarQuery = useQuery({
    queryKey: ["home", "activity-calendar"],
    queryFn: () => progress.loadActivityCalendar(35),
  });
  const calendar = calendarQuery.data;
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

  const reviewReady = Boolean(preview && preview.available_count > 0);
  // Never claim "caught up" before the server answered.
  const reviewTitle = !preview
    ? reviewQuery.isError
      ? "Review status is unavailable"
      : "Checking your review queue…"
    : reviewReady
      ? `${reviewCountText(preview.available_count, "item")} ready to review`
      : "You're all caught up";

  const readyVideos = videos
    .filter((v) => v.processing_status === "ready")
    .slice(0, 3);
  const assessed = skills.filter((s) => s.sample_count > 0).slice(0, 3);
  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <section className="stack home-screen">
      <div className="page-head home-head">
        <div className="stack tight">
          <p className="home-date">
            {now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}
          </p>
          <h1>Home</h1>
          <p className="home-greeting">{greeting} — ready for a few minutes?</p>
        </div>
      </div>

      {loading ? <p role="status">Loading your dashboard…</p> : null}
      {failed && !loading ? (
        <ErrorCard
          message="Some of your dashboard could not be loaded."
          onRetry={refresh}
        />
      ) : null}

      <StudyPlanCard />
      <QuickReviewCard />

      <div className="home-top">
      <div className="home-hero">
        <span className="home-hero-ring" aria-hidden="true" />
        <div className="home-hero-body">
          <h2 className="home-hero-eyebrow">Review</h2>
          <p className="home-hero-title">{reviewTitle}</p>
          {preview ? (
            <p className="home-hero-text">
              {reviewReady ? "Review is available now." : "No review is available right now."}
            </p>
          ) : null}
        </div>
        <Link className="btn home-hero-cta" to="/review">
          Open Review
        </Link>
      </div>
      <section className="streak-card" aria-labelledby="home-streak">
        <div className="streak-head">
          <h2 id="home-streak">Your streak</h2>
          {calendar ? (
            <span className="streak-value">
              {calendar.current_streak_days} day{calendar.current_streak_days === 1 ? "" : "s"}
            </span>
          ) : null}
        </div>
        {calendar ? (
          <>
            <ActivityHeatmap days={calendar.days} label="Practice in the last 5 weeks" />
            <span className="muted small">Last 5 weeks · darker means more practice</span>
          </>
        ) : calendarQuery.isError ? (
          <p className="muted small">Your practice calendar is unavailable right now.</p>
        ) : (
          <p className="muted small" role="status">Loading your practice days…</p>
        )}
      </section>
      </div>

      <section className="home-section" aria-labelledby="home-continue">
        <div className="home-section-head">
          <h2 id="home-continue">Continue watching</h2>
          <Link className="home-section-link" to="/library">
            {videos.length === 0 ? "Open Library" : "Continue in Library"}
          </Link>
        </div>
        {readyVideos.length === 0 ? (
          <p className="muted">
            {videos.length === 0
              ? "Add a video to your Library to begin."
              : "Pick up from your Library. Your videos are ready whenever you are."}
          </p>
        ) : (
          <div className="home-videos">
            {readyVideos.map((video) => (
              <Link key={video.library_item_id} className="home-video" to={`/library/videos/${video.library_item_id}`}>
                <span className="home-video-thumb">
                  {video.thumbnail_url ? <img src={video.thumbnail_url} alt="" loading="lazy" /> : null}
                </span>
                <span className="home-video-body">
                  <strong>{video.title}</strong>
                  <span className="muted small">
                    {formatDuration(video.duration_ms)}
                    {video.learning_status === "ready"
                      ? ` · ${video.learning_object_count} learning item${video.learning_object_count === 1 ? "" : "s"}`
                      : ""}
                  </span>
                </span>
              </Link>
            ))}
          </div>
        )}
      </section>

      <div className="home-practice">
        <Link className="home-tile-link accent" to="/companion?entry=home">
          <span className="home-tile-icon companion" aria-hidden="true" />
          <span className="home-tile-text">
            <strong>Talk with your companion</strong>
            <span>A short voice chat using words from your videos.</span>
          </span>
        </Link>
        <Link className="home-tile-link soft" to="/speaking">
          <span className="home-tile-icon speaking" aria-hidden="true" />
          <span className="home-tile-text">
            <strong>Speak for one minute</strong>
            <span>Hints pop up with words you already know.</span>
          </span>
        </Link>
        <div className="home-skills">
          <div className="home-section-head">
            <h2>Your progress</h2>
            <Link className="home-section-link" to="/progress">
              View Progress
            </Link>
          </div>
          {assessedSkillCount === 0 ? (
            <p className="muted small">Your practice progress will appear here after assessment.</p>
          ) : (
            <>
              <p className="muted small">
                Practice evidence is available for {assessedSkillCount} skill{assessedSkillCount === 1 ? "" : "s"}.
              </p>
              <ul className="home-skill-bars">
                {assessed.map((s) => {
                  const pct = Math.round(s.score * 100);
                  return (
                    <li key={`${s.language_code}-${s.skill}`}>
                      <span className="capitalize">{s.skill}</span>
                      <span className="skill-bar" aria-hidden="true">
                        <span className="skill-bar-fill" style={{ width: `${pct}%` }} />
                      </span>
                      <span className="home-skill-pct">{pct}%</span>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>
      </div>

    </section>
  );
}

function formatDuration(durationMs: number | null): string {
  if (durationMs === null || durationMs <= 0) return "Video";
  const totalSeconds = Math.floor(durationMs / 1000);
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, "0")}`;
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
