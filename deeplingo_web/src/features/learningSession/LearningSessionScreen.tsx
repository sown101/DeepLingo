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

// Video practice, the ADR-020 "I know this" check on one occurrence (knownCheck), or a saved word's
// example (examplePractice). All run the same server-graded session; only the server decides whether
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
      : knownCheck
        ? learningSession.startKnownCheck(libraryItemId, learningObjectId)
        : learningSession.startOrResume(libraryItemId),
    next: (sessionId) => learningSession.next(sessionId),
  }, libraryItemId);
  const { state, busy } = runner;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1>{examplePractice ? "Practise a word" : knownCheck ? "Quick check" : "Practice"}</h1>
        <Link className="btn ghost" to={examplePractice ? "/words" : `/library/videos/${libraryItemId}`}>
          Leave practice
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

      {state.phase === "completed" && !knownCheck && !examplePractice ? (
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

      <SessionErrorCard
        state={state}
        exit={{ to: `/library/videos/${libraryItemId}`, label: "Back to video" }}
        onRestart={() => runner.dispatch({ type: "START" })}
        onContinue={() => void runner.continueNext()}
        onRetryAssessment={() => void runner.retryAssessment()}
        onRetrySubmission={() => void runner.retrySubmission()}
      />
    </section>
  );
}
