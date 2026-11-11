import { Link } from "react-router-dom";
import { ApiError } from "../../lib/api/errors";
import {
  McqRenderer,
  ClozeRenderer,
  DictationRenderer,
  UnknownActivityRenderer,
} from "../shared/activities/ActivityRenderers";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";
import type { LearningSessionState } from "./learningSessionReducer";
import { T, tr } from "../../i18n/i18n";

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
    default:
      return <UnknownActivityRenderer activity={props.activity} />;
  }
}

export function SessionProgress({ state }: { state: LearningSessionState }) {
  if (state.activityCount <= 0) return null;
  return (
    <div className="session-progress">
      <span className="session-progress-label"><T>Practice progress</T></span>
      <strong className="session-progress-count"><T done={state.completedCount} total={state.activityCount}>{"{done} of {total}"}</T></strong>
      <span className="session-progress-bar" aria-hidden="true">
        <span style={{ width: `${Math.min(100, (state.completedCount / state.activityCount) * 100)}%` }} />
      </span>
    </div>
  );
}

export function SessionStatus({ state }: { state: LearningSessionState }) {
  if (state.phase === "starting" || state.phase === "loadingActivity" || state.phase === "loadingNext") {
    return <p role="status"><T>Loading…</T></p>;
  }
  if (state.phase === "submitting") return <p role="status"><T>Submitting your answer…</T></p>;
  return null;
}

export function UnknownActivityCard({ activity, onContinue }: { activity: ParsedActivity; onContinue: () => void }) {
  return (
    <div className="card">
      <UnknownActivityRenderer activity={activity} />
      <button type="button" className="dl-btn dl-btn--primary" onClick={onContinue}>
        <T>Continue</T>
      </button>
    </div>
  );
}

export function FeedbackCard({
  feedback,
  onContinue,
  busy,
}: {
  feedback: { outcome: string; correct: boolean; score: number; feedbackText: string };
  onContinue: () => void;
  busy: boolean;
}) {
  const headline =
    feedback.outcome === "correct"
      ? "Correct."
      : "Not quite.";
  return (
    <div className="card feedback-card" data-outcome={feedback.outcome}>
      <h2 className={feedbackClass(feedback.outcome)}><T>{headline}</T></h2>
      {feedback.feedbackText ? <p className="muted">{feedback.feedbackText}</p> : null}
      <button type="button" className="dl-btn dl-btn--primary" onClick={onContinue} disabled={busy}>
        {busy ? <T>Loading…</T> : <T>Continue</T>}
      </button>
    </div>
  );
}

export function SessionErrorCard({
  state,
  exit,
  onRestart,
  onContinue,
  onRetrySubmission,
}: {
  state: LearningSessionState;
  exit?: { to: string; label: string };
  onRestart: () => void;
  onContinue: () => void;
  onRetrySubmission: () => void;
}) {
  if (state.phase !== "failure" || !state.error) return null;
  return (
    <div className="card error-card" role="alert">
      <h2><T>{errorTitle(state.error.scope)}</T></h2>
      <p>{state.error.message}</p>
      <div className="row">
        {state.error.scope === "start" ? (
          <button type="button" className="dl-btn dl-btn--primary" onClick={onRestart}>
            <T>Retry</T>
          </button>
        ) : null}
        {state.error.scope === "next" || state.error.scope === "materialization" ? (
          <button type="button" className="dl-btn dl-btn--primary" onClick={onContinue}>
            <T>Retry</T>
          </button>
        ) : null}
        {state.error.scope === "answer" ? (
          <button type="button" className="dl-btn dl-btn--secondary" disabled={!state.error.retryable} onClick={onRetrySubmission}>
            <T>Retry submission</T>
          </button>
        ) : null}
        {exit ? <Link className="dl-btn dl-btn--plain" to={exit.to}>
          <T>{exit.label}</T>
        </Link> : null}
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
    case "answer":
      return "Your answer could not be confirmed";
    case "unsupported":
      return "Activity not supported";
    default:
      return "Something went wrong";
  }
}

// And M1 S5: why a session cannot start (server codes).
const START_MESSAGES: Record<string, string> = {
  practice_needs_more_words: "Save a few more words to practise this one.",
  word_known: "You already know this word.",
  example_unavailable: "This word has no example to practise yet. Open its examples first.",
  word_not_found: "This word is no longer in your words.",
  quick_review_empty: "Nothing to review right now. Save words while you watch to practise them here.",
  quick_review_notebook_not_found: "This notebook is unavailable for your learning language.",
  quick_review_scope_changed: "Your review selection changed. Restart to continue.",
  language_profile_required: "Choose your learning language first.",
};

export function startError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.detail.code === "practice_temporarily_unavailable") {
    return { scope: "start" as const, message: tr("Practice is temporarily unavailable. Please retry."), retryable: true };
  }
  if (api?.kind === "conflict" && api.detail.message === "submission_conflict") {
    return { scope: "start" as const, message: tr("The original submission conflicts with the stored response. It has not been replaced."), retryable: false };
  }
  const known = api ? START_MESSAGES[api.detail.code ?? ""] : undefined;
  if (known) {
    return { scope: "start" as const, message: known, retryable: false, code: api?.detail.code };
  }
  if (api?.kind === "conflict") {
    return {
      scope: "start" as const,
      message: tr("This video is not ready for practice yet."),
      retryable: false,
      code: api.detail.code,
    };
  }
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "start" as const, message: tr("We could not reach the server. Please retry."), retryable: true };
  }
  return { scope: "start" as const, message: tr("Practice could not start. Please retry."), retryable: true };
}

export function nextError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.detail.code === "quick_review_scope_changed") {
    return { scope: "start" as const, message: START_MESSAGES.quick_review_scope_changed,
      retryable: true, code: api.detail.code };
  }
  if (api?.detail.code === "practice_temporarily_unavailable") {
    return { scope: "next" as const, message: tr("Practice is temporarily unavailable. Please retry."), retryable: true };
  }
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "next" as const, message: tr("Loading the next activity timed out. You can safely retry."), retryable: true };
  }
  return {
    scope: "next" as const,
    message: tr("Loading the next activity failed. You can safely retry."),
    retryable: true,
  };
}

export function answerError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.kind === "network" || api?.kind === "timeout") {
    return { scope: "answer" as const, message: tr("We lost contact while submitting. Please retry."), retryable: true };
  }
  return {
    scope: "answer" as const,
    message: tr("Your answer could not be submitted. Please retry."),
    retryable: true,
  };
}
