import { useEffect, useReducer, useRef } from "react";
import { Link, useParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import {
  initialLearningSessionState,
  learningSessionReducer,
  canRetryAssessment,
} from "./learningSessionReducer";
import {
  McqRenderer,
  ClozeRenderer,
  DictationRenderer,
  TranslationRenderer,
  SentenceBuildRenderer,
  UnknownActivityRenderer,
} from "../shared/activities/ActivityRenderers";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";
import { isActivityClosed } from "../shared/activities/activityAttemptApi";

// Video practice, or (knownCheck) the ADR-020 "I know this" check on one occurrence. Both
// run the same server-graded session; only the server decides whether a word is known.
export function LearningSessionScreen(
  { knownCheck = false, examplePractice = false, quickReview = false }:
    { knownCheck?: boolean; examplePractice?: boolean; quickReview?: boolean } = {},
) {
  const { libraryItemId = "", learningObjectId = "", conceptId = "" } = useParams();
  const { learningSession } = useContainer();
  const [state, dispatch] = useReducer(learningSessionReducer, {
    ...initialLearningSessionState,
    libraryItemId,
  });

  // Refs guard against duplicate in-flight submissions and StrictMode double
  // effects; durable original-command recovery is owned by the shared adapter.
  const inFlight = useRef(false);
  const startGenerationRef = useRef(0);

  useEffect(() => {
    if (state.phase !== "starting") return;
    const generation = ++startGenerationRef.current;
    inFlight.current = true;
    (quickReview
      ? learningSession.startQuickReview()
      : examplePractice
      ? learningSession.startExamplePractice(conceptId)
      : knownCheck
        ? learningSession.startKnownCheck(libraryItemId, learningObjectId)
        : learningSession.startOrResume(libraryItemId))
      .then(async (start) => {
        if (generation !== startGenerationRef.current) return;
        dispatch({
          type: "START_SUCCEEDED",
          sessionId: start.session_id,
          activityCount: start.activity_count,
        });
        // A25: a pending answer to a question closed meanwhile is dropped; load the next one.
        if (await recoverAndAssess().catch((error) => { if (isActivityClosed(error)) return false; throw error; })) return;
        if (generation !== startGenerationRef.current) return;
        dispatch({ type: "LOAD_NEXT" });
        return learningSession
          .next(start.session_id)
          .then((result) => {
            if (generation !== startGenerationRef.current) return;
            dispatch({ type: "NEXT_SUCCEEDED", next: result.state, activity: result.activity });
          })
          .catch((error) => {
            if (generation !== startGenerationRef.current) return;
            dispatch({ type: "NEXT_FAILED", error: nextError(error) });
          });
      })
      .catch((error) => {
        if (generation !== startGenerationRef.current) return;
        dispatch({ type: "START_FAILED", error: startError(error) });
      })
      .finally(() => {
        inFlight.current = false;
      });
  }, [state.phase, libraryItemId, learningObjectId, conceptId, knownCheck, examplePractice, quickReview, learningSession]);


  async function recoverAndAssess() {
    const recovered = await learningSession.attempts.recoverPending?.();
    if (!recovered) return false;
    dispatch({ type: "RESTORE_PENDING", ...recovered });
    try {
      const feedback = await learningSession.attempts.assessAttempt(recovered.receipt.attemptId);
      dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
    } catch (error) {
      if (isActivityClosed(error)) throw error;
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
      if (isActivityClosed(error)) {
        inFlight.current = false;
        await continueNext();
        return;
      }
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
          receipt = await learningSession.attempts.submitAttempt(activity.sessionActivityId, answer);
        } catch (error) {
          if (isAmbiguous(error)) {
            dispatch({ type: "ATTEMPT_AMBIGUOUS" });
            return;
          }
          if (isActivityClosed(error)) {
            // A25: the question was closed ("Bỏ mục này") before the answer was stored; move on.
            inFlight.current = false;
            await continueNext();
            return;
          }
          dispatch({ type: "ATTEMPT_FAILED", error: { ...attemptError(error), retryable: !(error instanceof ApiError && error.kind === "conflict") } });
          return;
        }
        dispatch({ type: "ATTEMPT_SUCCEEDED", receipt });
      }
      dispatch({ type: "ASSESS" });
      try {
        const feedback = await learningSession.attempts.assessAttempt(receipt.attemptId);
        dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
      } catch (error) {
        if (isActivityClosed(error)) {
          inFlight.current = false;
          await continueNext();
          return;
        }
        // Assessment retry must REUSE the same Attempt; the receipt is kept.
        dispatch({ type: "ASSESSMENT_FAILED", error: assessmentError(error) });
      }
    } finally {
      inFlight.current = false;
    }
  }

  // M1 S7d: "Bỏ mục này" takes the word out of Quick review and moves on; it is not an answer.
  async function skipItem(activity: ParsedActivity) {
    if (!state.sessionId || inFlight.current) return;
    inFlight.current = true;
    try {
      await learningSession.skipQuickReviewItem(state.sessionId, activity.sessionActivityId);
    } catch {
      inFlight.current = false;
      dispatch({ type: "NEXT_FAILED", error: { scope: "next", message: "We could not remove this word. Please try again.", retryable: true } });
      return;
    }
    inFlight.current = false;
    await continueNext();
  }

  async function retryAssessment() {
    if (!state.attempt || inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "ASSESS" });
    try {
      const feedback = await learningSession.attempts.assessAttempt(state.attempt.attemptId);
      dispatch({ type: "ASSESSMENT_SUCCEEDED", feedback });
    } catch (error) {
      if (isActivityClosed(error)) {
        inFlight.current = false;
        await continueNext();
        return;
      }
      dispatch({ type: "ASSESSMENT_FAILED", error: assessmentError(error) });
    } finally {
      inFlight.current = false;
    }
  }

  async function continueNext() {
    if (!state.sessionId || inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "CONTINUE" });
    try {
      const result = await learningSession.next(state.sessionId);
      dispatch({ type: "NEXT_SUCCEEDED", next: result.state, activity: result.activity });
    } catch (error) {
      dispatch({ type: "NEXT_FAILED", error: nextError(error) });
    } finally {
      inFlight.current = false;
    }
  }

  useEffect(() => {
    if (state.phase === "ready" && state.activity?.payload.kind === "unknown") {
      // Unknown execution cannot submit; learner can only leave or continue.
    }
  }, [state.phase, state.activity]);

  const isBusy =
    state.phase === "submittingAttempt" || state.phase === "assessing" || state.phase === "loadingNext";
  const progressLabel =
    state.activityCount > 0
      ? `${state.completedCount} of ${state.activityCount}`
      : null;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1>{quickReview ? "Quick review" : examplePractice ? "Practise a word" : knownCheck ? "Quick check" : "Practice"}</h1>
        <Link className="btn ghost" to={quickReview ? "/home" : examplePractice ? "/words" : `/library/videos/${libraryItemId}`}>
          Leave practice
        </Link>
      </div>
      {progressLabel ? (
        <div className="session-progress">
          <span className="session-progress-label">Practice progress</span>
          <strong className="session-progress-count">{progressLabel}</strong>
          <span className="session-progress-bar" aria-hidden="true">
            <span style={{ width: `${Math.min(100, (state.completedCount / state.activityCount) * 100)}%` }} />
          </span>
        </div>
      ) : null}

      {state.phase === "starting" || state.phase === "loadingActivity" || state.phase === "loadingNext" ? (
        <p role="status">Loading…</p>
      ) : null}

      {state.phase === "ready" && state.activity ? (
        <div className="card activity-card">
          <ActivitySwitch
            activity={state.activity}
            busy={isBusy}
            onSubmit={(answer) => {
              void runActivityLifecycle(state.activity!, answer);
            }}
          />
          {quickReview ? (
            <QuickReviewActions activity={state.activity} busy={isBusy} onSkip={() => void skipItem(state.activity!)} />
          ) : null}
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
        <FeedbackCard
          feedback={state.feedback}
          onContinue={() => void continueNext()}
          busy={isBusy}
        />
      ) : null}

      {state.phase === "completed" && knownCheck ? (
        <div className="card complete-card" aria-live="polite">
          <h2>{state.known ? "Marked as known" : "Keep practising this word"}</h2>
          <p>
            {state.known
              ? "You got every question right, so this word will not come up in new practice. It stays in your reviews, spaced far apart."
              : "Not every answer was right, so this word stays in your practice. Your answers were saved."}
          </p>
          <div className="row">
            <Link className="btn primary" to={`/library/videos/${libraryItemId}/watch`}>
              Back to video
            </Link>
            <Link className="btn secondary" to="/words">
              My words
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "completed" && examplePractice ? (
        <div className="card complete-card" aria-live="polite">
          <h2>Practice complete</h2>
          <p>Your answer was saved. This word comes back in your reviews.</p>
          <div className="row">
            <Link className="btn primary" to="/words">
              My words
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "completed" && quickReview ? (
        <div className="card complete-card" aria-live="polite">
          <h2>Quick review done</h2>
          <p>
            Your answers set when each word comes back. Practice only: they do not change any score.
          </p>
          <div className="row">
            <Link className="btn primary" to="/home">
              Home
            </Link>
            <Link className="btn secondary" to="/words">
              My words
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "completed" && !knownCheck && !examplePractice && !quickReview ? (
        <div className="card complete-card">
          <h2>Practice complete</h2>
          <p>Your progress has been saved.</p>
          <div className="row">
            <Link className="btn primary" to={`/library/videos/${libraryItemId}`}>
              Back to video
            </Link>
            <Link className="btn secondary" to="/library">
              Library
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "failure" && state.error ? (
        <div className="card error-card" role="alert">
          <h2>{errorTitle(state.error.scope)}</h2>
          <p>{state.error.message}</p>
          <div className="row">
            {state.error.scope === "start" ? (
              <button
                type="button"
                className="btn primary"
                onClick={() => dispatch({ type: "START" })}
              >
                Retry
              </button>
            ) : null}
            {state.error.scope === "next" || state.error.scope === "materialization" ? (
              <button type="button" className="btn primary" onClick={() => void continueNext()}>
                Retry
              </button>
            ) : null}
            {canRetryAssessment(state) ? (
              <button type="button" className="btn primary" onClick={() => void retryAssessment()}>
                Retry assessment
              </button>
            ) : null}
            {state.error.scope === "attempt" ? (
              <button type="button" className="btn secondary" disabled={!state.error.retryable} onClick={() => void retrySubmission()}>
                Retry submission
              </button>
            ) : null}
            <Link className="btn ghost" to={`/library/videos/${libraryItemId}`}>
              Back to video
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function ActivitySwitch(props: {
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

function FeedbackCard({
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

function isAmbiguous(error: unknown): boolean {
  // Ambiguous outcome: network/timeout failure on the Attempt POST. The
  // request may or may not have committed; blind resubmission is forbidden.
  return error instanceof ApiError && (error.kind === "network" || error.kind === "timeout");
}

// ADR-020 section 7: why a saved word cannot be practised from its example (server codes).
const WORD_PRACTICE_MESSAGES: Record<string, string> = {
  practice_needs_more_words: "Save a few more words to practise this one.",
  word_known: "You already know this word.",
  example_unavailable: "This word has no example to practise yet. Open its examples first.",
  word_not_found: "This word is no longer in your words.",
  quick_review_empty: "Nothing to review right now. Save words while you watch to practise them here.",
  language_profile_required: "Choose your learning language first.",
};

function startError(error: unknown) {
  const api = error instanceof ApiError ? error : null;
  if (api?.detail.code === "practice_temporarily_unavailable") {
    return { scope: "start" as const, message: "Practice is temporarily unavailable. Please retry.", retryable: true };
  }
  if (api?.kind === "conflict" && api.detail.message === "submission_conflict") {
    return { scope: "start" as const, message: "The original submission conflicts with the stored response. It has not been replaced.", retryable: false };
  }
  const wordMessage = api ? WORD_PRACTICE_MESSAGES[api.detail.code ?? ""] : undefined;
  if (wordMessage) {
    return { scope: "start" as const, message: wordMessage, retryable: false, code: api?.detail.code };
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

function nextError(error: unknown) {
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

function attemptError(error: unknown) {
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

function assessmentError(_error: unknown) {
  return {
    scope: "assessment" as const,
    message: "Your answer was saved but assessment failed. You can retry assessment.",
    retryable: true,
  };
}

const EXAMPLE_SOURCE: Record<string, string> = {
  dictionary: "a dictionary example",
  corpus: "an example from a sentence collection",
  generated: "an example written by AI and checked",
};

// M1 S7d: where the sentence comes from, and a way out of Quick review for this word.
function QuickReviewActions({ activity, busy, onSkip }: { activity: ParsedActivity; busy: boolean; onSkip: () => void }) {
  const context = activity.payload.kind === "mcq" ? activity.payload.execution.context ?? null : null;
  return (
    <div className="row between quick-review-actions">
      {context?.kind === "video" ? (
        <Link className="btn ghost small" to={`/library/videos/${context.library_item_id}/watch?at=${context.start_ms}`}>
          Xem ngữ cảnh
        </Link>
      ) : context?.kind === "example" ? (
        <span className="muted small">From {EXAMPLE_SOURCE[context.source_kind] ?? "an example sentence"}</span>
      ) : (
        <span />
      )}
      <button type="button" className="btn ghost small" onClick={onSkip} disabled={busy}>
        Bỏ mục này
      </button>
    </div>
  );
}
