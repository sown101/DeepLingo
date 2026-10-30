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

// The "I know this" check on one occurrence (knownCheck), or a saved word's example (examplePractice). All run the same server-graded session; only the server decides whether
// a word is known. Quick review has its own screen (QuickReviewScreen).
export function LearningSessionScreen(
  { knownCheck = false, examplePractice = false }: { knownCheck?: boolean; examplePractice?: boolean } = {},
) {
  const { libraryItemId = "", learningObjectId = "", conceptId = "" } = useParams();
  const { learningSession } = useContainer();
  const runner = useSessionRunner({
    key: [knownCheck, examplePractice, libraryItemId, learningObjectId, conceptId].join(":"),
    start: () => examplePractice
      ? learningSession.startExamplePractice(conceptId)
      : learningSession.startKnownCheck(libraryItemId, learningObjectId),
    next: (sessionId) => learningSession.next(sessionId),
  }, libraryItemId);
  const { state, busy } = runner;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1>{examplePractice ? <T>Practise a word</T> : <T>Quick check</T>}</h1>
        <Link className="btn ghost" to={examplePractice ? "/words" : `/library/videos/${libraryItemId}`}>
          <T>Leave practice</T>
        </Link>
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

      {state.phase === "completed" && knownCheck ? (
        <div className="card complete-card" aria-live="polite">
          <h2>{state.known ? <T>Marked as known</T> : <T>Keep practising this word</T>}</h2>
          <p>
            {state.known
              ? <T>You got every question right, so this word will not come up in new practice. It stays in your reviews, spaced far apart.</T>
              : <T>Not every answer was right, so this word stays in your practice. Your answers were saved.</T>}
          </p>
          <div className="row">
            <Link className="btn primary" to={`/library/videos/${libraryItemId}/watch`}>
              <T>Back to video</T>
            </Link>
            <Link className="btn secondary" to="/words">
              <T>My words</T>
            </Link>
          </div>
        </div>
      ) : null}

      {state.phase === "completed" && examplePractice ? (
        <div className="card complete-card" aria-live="polite">
          <h2><T>Practice complete</T></h2>
          <p><T>Your answer was saved. This word comes back in your reviews.</T></p>
          <div className="row">
            <Link className="btn primary" to="/words">
              <T>My words</T>
            </Link>
          </div>
        </div>
      ) : null}

      <SessionErrorCard
        state={state}
        exit={{ to: `/library/videos/${libraryItemId}`, label: "Back to video" }}
        onRestart={() => runner.dispatch({ type: "START" })}
        onContinue={() => void runner.continueNext()}
        onRetrySubmission={() => void runner.retrySubmission()}
      />
    </section>
  );
}
