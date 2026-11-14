import { Link, useParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { useSessionRunner } from "./useSessionRunner";
import {
  ActivitySwitch,
  FeedbackCard,
  SessionErrorCard,
  SessionProgress,
  SessionStatus,
  UnknownActivityCard,
} from "./sessionParts";
import { T } from "../../i18n/i18n";

// The "I know this" check on one occurrence: a short server-graded session; only the server decides
// whether a word is known. Quick review has its own screen (QuickReviewScreen). The one-word example
// practice that also ran here was removed on 2026-11-05.
export function LearningSessionScreen() {
  const { libraryItemId = "", learningObjectId = "" } = useParams();
  const { learningSession } = useContainer();
  const runner = useSessionRunner({
    key: `known:${libraryItemId}:${learningObjectId}`,
    start: () => learningSession.startKnownCheck(libraryItemId, learningObjectId),
    next: (sessionId) => learningSession.next(sessionId),
  }, libraryItemId);
  const { state, busy } = runner;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1><T>Quick check</T></h1>
      </div>
      <SessionProgress state={state} />
      <SessionStatus state={state} />

      {state.phase === "ready" && state.activity ? (
        <div className="card activity-card">
          <ActivitySwitch
            activity={state.activity}
            busy={busy}
            onSubmit={(answer) => {
              void runner.submit(state.activity!, answer);
            }}
          />
        </div>
      ) : null}

      {state.phase === "ready" && state.activity?.payload.kind === "unknown" ? (
        <UnknownActivityCard activity={state.activity} onContinue={() => void runner.continueNext()} />
      ) : null}

      {state.phase === "feedback" && state.feedback ? (
        <FeedbackCard feedback={state.feedback} onContinue={() => void runner.continueNext()} busy={busy} />
      ) : null}

      {state.phase === "completed" ? (
        <div className="card complete-card" aria-live="polite">
          <h2>{state.known ? <T>Marked as known</T> : <T>Keep practising this word</T>}</h2>
          <p>
            {state.known
              ? <T>You got every question right, so this word will not come up in new practice. It stays in your reviews, spaced far apart.</T>
              : <T>Not every answer was right, so this word stays in your practice. Your answers were saved.</T>}
          </p>
          <div className="row">
            <Link className="dl-btn dl-btn--primary" to={`/library/videos/${libraryItemId}/watch`}>
              <T>Back to video</T>
            </Link>
            <Link className="dl-btn dl-btn--secondary" to="/words">
              <T>My words</T>
            </Link>
          </div>
        </div>
      ) : null}

      <SessionErrorCard
        state={state}
        exit={{ to: `/library/videos/${libraryItemId}/watch`, label: "Back to video" }}
        onRestart={() => runner.dispatch({ type: "START" })}
        onContinue={() => void runner.continueNext()}
        onRetrySubmission={() => void runner.retrySubmission()}
      />
    </section>
  );
}
