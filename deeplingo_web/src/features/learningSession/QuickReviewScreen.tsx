import { Link, useSearchParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { McqRenderer } from "../shared/activities/ActivityRenderers";
import type { ParsedActivity } from "../shared/activities/activityModels";
import { useSessionRunner } from "./useSessionRunner";
import {
  FeedbackCard,
  SessionErrorCard,
  SessionProgress,
  SessionStatus,
  UnknownActivityCard,
} from "./sessionParts";

// M1 S5/S7d Quick review: a server-built batch of meaning questions (MCQ only). The server picks the
// words, serves the stored questions through its own next and applies answers to the review schedule.
export function QuickReviewScreen() {
  const [params] = useSearchParams();
  const groupId = params.get("group_id") || undefined;
  return <QuickReviewSession key={groupId ?? "all"} groupId={groupId} />;
}

function QuickReviewSession({ groupId }: { groupId?: string }) {
  const { learningSession } = useContainer();
  const runner = useSessionRunner({
    key: `quick-review:${groupId ?? "all"}`,
    start: () => learningSession.startQuickReview(groupId),
    next: (sessionId) => learningSession.nextQuickReview(sessionId),
  });
  const { state, busy } = runner;
  const activity = state.phase === "ready" ? state.activity : null;

  return (
    <section className="stack session-screen">
      <div className="page-head">
        <h1>Quick review</h1>
        <Link className="btn ghost" to="/home">
          Leave practice
        </Link>
      </div>
      {groupId ? <Link className="small" to={`/words/lists/${encodeURIComponent(groupId)}`}>Back to notebook</Link> : null}
      <SessionProgress state={state} />
      <SessionStatus state={state} />

      {activity?.payload.kind === "mcq" ? (
        <div className="card activity-card">
          <McqRenderer activity={activity} busy={busy} onSubmit={(answer) => void runner.submit(activity, answer)} />
          <QuickReviewActions
            activity={activity}
            busy={busy}
            onSkip={() => void runner.runThenContinue(
              (sessionId) => learningSession.skipQuickReviewItem(sessionId, activity.sessionActivityId),
              "We could not remove this word. Please try again.",
            )}
          />
        </div>
      ) : activity ? (
        // Quick review serves only meaning questions; anything else is never answered here.
        <UnknownActivityCard activity={activity} onContinue={() => void runner.continueNext()} />
      ) : null}

      {state.phase === "feedback" && state.feedback ? (
        <FeedbackCard feedback={state.feedback} onContinue={() => void runner.continueNext()} busy={busy} />
      ) : null}

      {state.phase === "completed" ? (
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

      <SessionErrorCard
        state={state}
        exit={{ to: "/home", label: "Home" }}
        onRestart={() => runner.dispatch({ type: "START" })}
        onContinue={() => void runner.continueNext()}
        onRetrySubmission={() => void runner.retrySubmission()}
      />
    </section>
  );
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
