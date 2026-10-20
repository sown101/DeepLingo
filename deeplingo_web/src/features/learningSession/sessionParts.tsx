import { Link } from "react-router-dom";
import { ApiError } from "../../lib/api/errors";
import {
  McqRenderer,
  ClozeRenderer,
  DictationRenderer,
  TranslationRenderer,
  SentenceBuildRenderer,
  UnknownActivityRenderer,
} from "../shared/activities/ActivityRenderers";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";
import { canRetryAssessment, type LearningSessionState } from "./learningSessionReducer";

// Presentation shared by the session screens (practice, checks, Quick review).

export function ActivitySwitch(props: {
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

export function SessionProgress({ state }: { state: LearningSessionState }) {
  if (state.activityCount <= 0) return null;
  return (
    <div className="session-progress">
      <span className="session-progress-label">Practice progress</span>
      <strong className="session-progress-count">{`${state.completedCount} of ${state.activityCount}`}</strong>
      <span className="session-progress-bar" aria-hidden="true">
        <span style={{ width: `${Math.min(100, (state.completedCount / state.activityCount) * 100)}%` }} />
      </span>
    </div>
  );
}

export function SessionStatus({ state }: { state: LearningSessionState }) {
  if (state.phase === "starting" || state.phase === "loadingActivity" || state.phase === "loadingNext") {
    return <p role="status">Loading…</p>;
  }
  if (state.phase === "submittingAttempt") return <p role="status">Submitting your answer…</p>;
  if (state.phase === "assessing") return <p role="status">Checking your answer…</p>;
  return null;
}

export function UnknownActivityCard({ activity, onContinue }: { activity: ParsedActivity; onContinue: () => void }) {
  return (
    <div className="card">
      <UnknownActivityRenderer activity={activity} />
      <button type="button" className="btn primary" onClick={onContinue}>
        Continue
      </button>
    </div>
  );
}

export function FeedbackCard({
  feedback,
  onContinue,
  busy,
}: {
  feedback: { outcome: string; correct: boolean | null; score: number | null; feedbackText: string | null };
  onContinue: () => void;
  busy: boolean;
}) {
  const headline =
    feedback.outcome === "correct"
      ? "Correct."
      : feedback.outcome === "incorrect"
        ? "Not quite."
        : feedback.outcome === "partial"
          ? "Partly correct."
          : "Unable to assess confidently — try again.";
  return (
    <div className="card feedback-card" data-outcome={feedback.outcome}>
      <h2 className={feedbackClass(feedback.outcome)}>{headline}</h2>
      {feedback.feedbackText ? <p className="muted">{feedback.feedbackText}</p> : null}
      <button type="button" className="btn primary" onClick={onContinue} disabled={busy}>
        {busy ? "Loading…" : "Continue"}
      </button>
    </div>
  );
}

export function SessionErrorCard({
  state,
  exit,
  onRestart,
  onContinue,
  onRetryAssessment,
  onRetrySubmission,
}: {
  state: LearningSessionState;
  exit: { to: string; label: string };
  onRestart: () => void;
  onContinue: () => void;
  onRetryAssessment: () => void;
  onRetrySubmission: () => void;
}) {
  if (state.phase !== "failure" || !state.error) return null;
  return (
    <div className="card error-card" role="alert">
      <h2>{errorTitle(state.error.scope)}</h2>
      <p>{state.error.message}</p>
      <div className="row">
        {state.error.scope === "start" ? (
          <button type="button" className="btn primary" onClick={onRestart}>
            Retry
          </button>
        ) : null}
        {state.error.scope === "next" || state.error.scope === "materialization" ? (
          <button type="button" className="btn primary" onClick={onContinue}>
            Retry
          </button>
        ) : null}
        {canRetryAssessment(state) ? (
          <button type="button" className="btn primary" onClick={onRetryAssessment}>
            Retry assessment
          </button>
        ) : null}
        {state.error.scope === "attempt" ? (
          <button type="button" className="btn secondary" disabled={!state.error.retryable} onClick={onRetrySubmission}>
            Retry submission
          </button>
        ) : null}
        <Link className="btn ghost" to={exit.to}>
          {exit.label}
        </Link>
      </div>
    </div>
  );
}

function feedbackClass(outcome: string): string {
  switch (outcome) {
    case "correct":
      return "feedback correct";
    case "incorrect":
      return "feedback incorrect";
    case "partial":
      return "feedback partial";
    default:
      return "feedback";
  }
}

function errorTitle(scope: string): string {
  switch (scope) {
    case "start":
      return "Practice could not start";
    case "next":
      return "Loading the next activity failed";
    case "materialization":
      return "Activity unavailable";
    case "attempt":
      return "Your answer could not be confirmed";
    case "assessment":
      return "Assessment failed";
    case "unsupported":
      return "Activity not supported";
    default:
      return "Something went wrong";
  }
}

// ADR-020 section 7 and M1 S5: why a session cannot start (server codes).
const START_MESSAGES: Record<string, string> = {
  practice_needs_more_words: "Save a few more words to practise this one.",
  word_known: "You already know this word.",
  example_unavailable: "This word has no example to practise yet. Open its examples first.",
  word_not_found: "This word is no longer in your words.",
  quick_review_empty: "Nothing to review right now. Save words while you watch to practise them here.",
  language_profile_required: "Choose your learning language first.",
};

export function startError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.detail.code === "practice_temporarily_unavailable") {
    return { scope: "start" as const, message: "Practice is temporarily unavailable. Please retry.", retryable: true };
  }
  if (api?.kind === "conflict" && api.detail.message === "submission_conflict") {
    return { scope: "start" as const, message: "The original submission conflicts with the stored response. It has not been replaced.", retryable: false };
  }
  const known = api ? START_MESSAGES[api.detail.code ?? ""] : undefined;
  if (known) {
    return { scope: "start" as const, message: known, retryable: false, code: api?.detail.code };
  }
  if (api?.kind === "conflict") {
    return {
      scope: "start" as const,
      message: "This video is not ready for practice yet.",
      retryable: false,
      code: api.detail.code,
    };
  }
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "start" as const, message: "We could not reach the server. Please retry.", retryable: true };
  }
  return { scope: "start" as const, message: "Practice could not start. Please retry.", retryable: true };
}

export function nextError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.detail.code === "practice_temporarily_unavailable") {
    return { scope: "next" as const, message: "Practice is temporarily unavailable. Please retry.", retryable: true };
  }
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "next" as const, message: "Loading the next activity timed out. You can safely retry.", retryable: true };
  }
  return {
    scope: "next" as const,
    message: "Loading the next activity failed. You can safely retry.",
    retryable: true,
  };
}

export function attemptError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "attempt" as const, message: "We lost contact while submitting. Please retry.", retryable: true };
  }
  return {
    scope: "attempt" as const,
    message: "Your answer could not be submitted. Please retry.",
    retryable: true,
  };
}

export function assessmentError(_error: unknown) {
  return {
    scope: "assessment" as const,
    message: "Your answer was saved but assessment failed. You can retry assessment.",
    retryable: true,
  };
}
