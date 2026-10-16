import { useEffect, useReducer, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import type { ReviewForecast, ReviewModeName } from "./reviewModels";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { initialReviewState, reviewReducer } from "./reviewReducer";
import { REVIEW_COUNT_CAP, reviewCountText } from "./reviewCount";
import {
  McqRenderer,
  ClozeRenderer,
  DictationRenderer,
  TranslationRenderer,
  SentenceBuildRenderer,
  UnknownActivityRenderer,
} from "../shared/activities/ActivityRenderers";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";

export function ReviewScreen() {
  const { review } = useContainer();
  // Read-only schedule overview; never drives the review session itself.
  const forecastQuery = useQuery({
    queryKey: ["review", "forecast"],
    queryFn: () => review.loadForecast(7),
    retry: false,
  });
  const [state, dispatch] = useReducer(reviewReducer, initialReviewState);
  const inFlight = useRef(false);
  // Presentation-only distinction between the available/start card and the
  // pending start request. The reducer/API phases and queue snapshot stay intact.
  const [startPending, setStartPending] = useState(false);

  useEffect(() => {
    if (state.phase !== "checking") return;
    if (inFlight.current) return;
    inFlight.current = true;
    Promise.resolve().then(async () => {
      if (await recoverAndAssess()) return null;
      return review.previewQueue(REVIEW_COUNT_CAP);
    })
      .then((preview) => {
        if (!preview) return;
        if (preview.available_count > 0) dispatch({ type: "QUEUE_SUCCEEDED", preview });
        else dispatch({ type: "QUEUE_EMPTY" });
      })
      .catch((error) => {
        const conflict = error instanceof ApiError && error.kind === "conflict";
        dispatch({
          type: "QUEUE_FAILED",
          error: { scope: "start", message: conflict ? "Pending submission conflicts; it has not been replaced." : "Review availability could not be checked.", retryable: !conflict },
        });
      })
      .finally(() => {
        inFlight.current = false;
      });
  }, [state.phase, review]);

  async function startSession() {
    if (inFlight.current) return;
    inFlight.current = true;
    setStartPending(true);
    dispatch({ type: "START_SESSION" });
    try {
      const snapshot = await review.startOrResume(10);
      dispatch({ type: "START_SUCCEEDED", state: snapshot });
      if (await recoverAndAssess()) return;
      if (snapshot.status === "active") {
        const next = await review.nextActivity(snapshot.session!.id);
        dispatch({ type: "NEXT_SUCCEEDED", state: next, activity: undefined });
      }
    } catch (error) {
      const conflict = error instanceof ApiError && error.kind === "conflict";
      dispatch({
        type: "START_FAILED",
        error: { scope: "start", message: conflict ? "Pending submission conflicts; it has not been replaced." : "Review could not start. Please retry.", retryable: !conflict },
      });
    } finally {
      setStartPending(false);
      inFlight.current = false;
    }
  }

  async function continueNext() {
    if (!state.sessionId || inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "CONTINUE" });
    try {
      const snapshot = await review.nextActivity(state.sessionId);
      dispatch({ type: "NEXT_SUCCEEDED", state: snapshot, activity: undefined });
    } catch {
      dispatch({
        type: "NEXT_FAILED",
        error: { scope: "next", message: "Loading the next review item failed. You can safely retry.", retryable: true },
      });
    } finally {
      inFlight.current = false;
    }
  }


  async function recoverAndAssess() {
    const recovered = await review.attempts.recoverPending?.();
    if (!recovered) return false;
    dispatch({ type: "RESTORE_PENDING", ...recovered });
    try {
      const feedback = await review.attempts.assessAttempt(recovered.receipt.attemptId);
      dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
    } catch {
      dispatch({ type: "ASSESSMENT_FAILED", error: { scope: "assessment", message: "Your answer was saved. Retry assessment.", retryable: true } });
    }
    return true;
  }
  async function retrySubmission() {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      if (!await recoverAndAssess()) {
        dispatch({ type: "ATTEMPT_FAILED", error: { scope: "attempt", message: "No durable pending submission is available. Reload to read server state; do not replace an unknown submission.", retryable: false } });
      }
    }
    catch (error) {
      dispatch({ type: "ATTEMPT_FAILED", error: { scope: "attempt", message: "Pending answer could not be reconciled. It has not been replaced.", retryable: !(error instanceof ApiError && error.kind === "conflict") } });
    } finally { inFlight.current = false; }
  }

  async function runActivityLifecycle(activity: ParsedActivity, answer: ActivityAnswer) {
    if (inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "SUBMIT_ATTEMPT" });
    try {
      let receipt = state.attempt;
      if (!receipt) {
        try {
          receipt = await review.attempts.submitAttempt(activity.sessionActivityId, answer);
        } catch (error) {
          if (error instanceof ApiError && (error.kind === "network" || error.kind === "timeout")) {
            dispatch({ type: "ATTEMPT_AMBIGUOUS" });
          } else {
            dispatch({
              type: "ATTEMPT_FAILED",
              error: { scope: "attempt", message: "Your pending answer was not replaced. Retry reconciliation.", retryable: !(error instanceof ApiError && error.kind === "conflict") },
            });
          }
          return;
        }
        dispatch({ type: "ATTEMPT_SUCCEEDED", receipt });
      }
      dispatch({ type: "ASSESS" });
      try {
        const feedback = await review.attempts.assessAttempt(receipt.attemptId);
        dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
      } catch {
        dispatch({
          type: "ASSESSMENT_FAILED",
          error: {
            scope: "assessment",
            message: "Your answer was saved but assessment failed. You can retry assessment.",
            retryable: true,
          },
        });
      }
    } finally {
      inFlight.current = false;
    }
  }

  async function retryAssessment() {
    if (!state.attempt || inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "ASSESS" });
    try {
      const feedback = await review.attempts.assessAttempt(state.attempt.attemptId);
      dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
    } catch {
      dispatch({
        type: "ASSESSMENT_FAILED",
        error: {
          scope: "assessment",
          message: "Your answer was saved but assessment failed. You can retry assessment.",
          retryable: true,
        },
      });
    } finally {
      inFlight.current = false;
    }
  }

  const isBusy =
    state.phase === "submittingAttempt" || state.phase === "assessing" || state.phase === "loadingNext";
  const progressLabel = state.progress
    ? `${state.progress.completed} of ${state.progress.total} completed`
    : null;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1>Review</h1>
        <Link className="btn ghost small" to="/companion?entry=review">
          Talk through your review words
        </Link>
      </div>
      {progressLabel && state.progress ? (
        <div className="session-progress">
          <span className="session-progress-label">Review progress</span>
          <strong className="session-progress-count">{progressLabel}</strong>
          <span className="session-progress-bar" aria-hidden="true">
            <span
              style={{
                width: `${state.progress.total > 0 ? Math.min(100, (state.progress.completed / state.progress.total) * 100) : 0}%`,
              }}
            />
          </span>
        </div>
      ) : null}

      {state.phase === "checking" ? <p role="status">Checking review availability…</p> : null}
      {state.phase === "nothingDue" ? (
        <div className="card empty-state">
          <h2>No review is due</h2>
          <p className="muted">Come back later — review items appear when the server schedules them.</p>
          <Link className="btn primary" to="/home">
            Back to Home
          </Link>
        </div>
      ) : null}
      {state.phase === "loadingActivity" || state.phase === "loadingNext" ? (
        <p role="status">Loading…</p>
      ) : null}

      {state.phase === "starting" && state.queuePreview ? (
        <div className="review-hero">
          <div className="review-deck" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div className="review-hero-body">
            <h2>{startPending ? "Starting review" : "Review is available"}</h2>
            {state.queuePreview.available_count > 0 ? (
              <p className="review-hero-count">
                {reviewCountText(state.queuePreview.available_count, "item")} ready
              </p>
            ) : null}
            {startPending ? (
              <p role="status">Starting review…</p>
            ) : (
              <p className="review-hero-text">Start a review session when you are ready.</p>
            )}
            <button type="button" className="btn home-hero-cta" disabled={startPending} onClick={() => void startSession()}>
              {startPending ? "Starting…" : "Start review"}
            </button>
          </div>
        </div>
      ) : null}

      {(state.phase === "starting" || state.phase === "nothingDue") && forecastQuery.data ? (
        <ForecastPanel forecast={forecastQuery.data} />
      ) : null}

      {state.phase === "ready" && state.activity ? (
        <div className="card activity-card">
          <ReviewSwitch
            activity={state.activity}
            busy={isBusy}
            onSubmit={(answer) => {
              void runActivityLifecycle(state.activity!, answer);
            }}
          />
        </div>
      ) : null}

      {state.phase === "ready" && state.activity?.payload.kind === "unknown" ? (
        <div className="card">
          <UnknownActivityRenderer activity={state.activity} />
          <button type="button" className="btn primary" onClick={() => void continueNext()}>
            Continue
          </button>
        </div>
      ) : null}

      {state.phase === "submittingAttempt" ? <p role="status">Submitting your answer…</p> : null}
      {state.phase === "assessing" ? <p role="status">Checking your answer…</p> : null}

      {state.phase === "feedback" && state.feedback ? (
        <div className="card feedback-card" data-outcome={state.feedback.outcome}>
          <h2>{feedbackHeadline(state.feedback.outcome)}</h2>
          {state.feedback.feedbackText ? <p className="muted">{state.feedback.feedbackText}</p> : null}
          <button type="button" className="btn primary" onClick={() => void continueNext()}>
            Continue
          </button>
        </div>
      ) : null}

      {state.phase === "completed" ? (
        <div className="card complete-card">
          <h2>Review complete</h2>
          <p>Your progress has been saved.</p>
          <div className="row">
            <Link className="btn primary" to="/home">
              Back to Home
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "materializationFailed" ? (
        <div className="card error-card" role="alert">
          <h2>Review item unavailable</h2>
          <p>This review item could not be prepared. You can safely retry.</p>
          <button type="button" className="btn primary" onClick={() => void continueNext()}>
            Retry
          </button>
        </div>
      ) : null}

      {state.phase === "failure" && state.error ? (
        <div className="card error-card" role="alert">
          <h2>Review</h2>
          <p>{state.error.message}</p>
          <div className="row">
            {state.error.scope === "start" ? (
              <button type="button" className="btn primary" onClick={() => dispatch({ type: "CHECK_QUEUE" })}>
                Retry
              </button>
            ) : null}
            {state.error.scope === "next" ? (
              <button type="button" className="btn primary" onClick={() => void continueNext()}>
                Retry
              </button>
            ) : null}
            {state.error.scope === "assessment" && state.attempt ? (
              <button type="button" className="btn primary" onClick={() => void retryAssessment()}>
                Retry assessment
              </button>
            ) : null}
            {state.error.scope === "attempt" ? (
              <button type="button" className="btn secondary" disabled={!state.error.retryable} onClick={() => void retrySubmission()}>
                Retry submission
              </button>
            ) : null}
            <Link className="btn ghost" to="/home">
              Back to Home
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function ReviewSwitch(props: {
  activity: ParsedActivity;
  busy: boolean;
  onSubmit: (answer: ActivityAnswer) => void;
}) {
  switch (props.activity.payload.kind) {
    case "mcq":
      return <McqRenderer {...props} />;
    case "cloze":
      return <ClozeRenderer {...props} />;
    case "dictation":
      return <DictationRenderer {...props} />;
    case "translation":
      return <TranslationRenderer {...props} />;
    case "sentence_build":
      return <SentenceBuildRenderer {...props} />;
    default:
      return <UnknownActivityRenderer activity={props.activity} />;
  }
}

function feedbackHeadline(outcome: string): string {
  switch (outcome) {
    case "correct":
      return "Correct.";
    case "incorrect":
      return "Not quite.";
    case "partial":
      return "Partly correct.";
    default:
      return "Unable to assess confidently — try again.";
  }
}

const MODE_LABELS: Record<ReviewModeName, [string, string]> = {
  concept_to_meaning: ["Meaning", "See the word, recall its meaning"],
  meaning_to_concept: ["Recall", "See the meaning, recall the word"],
  audio_to_text: ["Listening", "Hear it, recognise it"],
  text_to_meaning: ["Reading", "Read it in context"],
  production_prompt: ["Production", "Use it in your own words"],
  shadowing_prompt: ["Shadowing", "Say it after the audio"],
};

function ForecastPanel({ forecast }: { forecast: ReviewForecast }) {
  const peak = Math.max(1, ...forecast.days.map((day) => day.due));
  return (
    <div className="forecast">
      <section className="card forecast-week" aria-labelledby="forecast-week">
        <h2 id="forecast-week">Coming up this week</h2>
        <ol className="forecast-bars">
          {forecast.days.map((day, index) => {
            const label = index === 0 ? "Today" : new Date(`${day.date}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short" });
            return (
              <li key={day.date} aria-label={`${label}: ${day.due} due`}>
                <span className="forecast-count">{day.due}</span>
                <span
                  className={index === 0 ? "forecast-bar today" : "forecast-bar"}
                  style={{ height: `${Math.max(4, (day.due / peak) * 100)}%`, animationDelay: `${index * 60}ms` }}
                />
                <span className="forecast-day">{label}</span>
              </li>
            );
          })}
        </ol>
      </section>
      {forecast.due_now_by_mode.length > 0 ? (
        <section className="forecast-modes" aria-label="Due now by review type">
          {forecast.due_now_by_mode.map((item) => (
            <div key={item.review_mode} className={`forecast-mode ${item.review_mode}`}>
              <span className="forecast-mode-icon" aria-hidden="true" />
              <span className="forecast-mode-text">
                <strong>{MODE_LABELS[item.review_mode][0]}</strong>
                <span>{MODE_LABELS[item.review_mode][1]}</span>
              </span>
              <span className="forecast-mode-count">{item.due}</span>
            </div>
          ))}
        </section>
      ) : null}
    </div>
  );
}
