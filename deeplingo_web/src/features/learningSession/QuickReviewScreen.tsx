import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { McqRenderer } from "../shared/activities/ActivityRenderers";
import type { ParsedActivity } from "../shared/activities/activityModels";
import { useSessionRunner } from "./useSessionRunner";
import { FamiliarizationCards } from "./FamiliarizationCards";
import { GrammarReview } from "./GrammarReview";
import {
  FeedbackCard,
  SessionErrorCard,
  SessionProgress,
  SessionStatus,
  UnknownActivityCard,
} from "./sessionParts";

// Familiarize reads existing words/examples. Review uses the server's stored MCQs and answer pipeline;
// only the server chooses questions, grades answers and changes the review schedule.
export function QuickReviewScreen() {
  const [params, setParams] = useSearchParams();
  const { onboarding, lists } = useContainer();
  const groupId = params.get("group_id") || undefined;
  const mode = params.get("mode") === "grammar" ? "grammar" : params.get("mode") === "familiarize" ? "familiarize" : "review";
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profile.data?.learning_language ?? undefined;
  const notebooks = useQuery({ queryKey: ["word-lists", language], queryFn: () => lists.list(language), enabled: !!language && mode !== "grammar" });
  function select(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next);
  }
  return <section className="stack session-screen review-screen">
    <div className="page-head"><h1>{mode === "grammar" ? "Ôn tập" : "Quick review"}</h1><Link className="btn ghost" to="/home">Leave practice</Link></div>
    <div className="review-controls">
      <div className="mode-tabs" role="tablist" aria-label="Review mode">
        {(["familiarize", "review", "grammar"] as const).map(value => <button key={value} type="button" role="tab"
          id={`review-tab-${value}`} aria-selected={mode === value} aria-controls="review-panel"
          className={mode === value ? "mode-tab active" : "mode-tab"} onClick={() => select("mode", value)}>
          {value === "grammar" ? "Ngữ pháp" : value === "familiarize" ? "Familiarize" : "Review"}
        </button>)}
      </div>
      {mode !== "grammar" ? <label className="stack tight" htmlFor="review-notebook">Notebook
        <select id="review-notebook" value={groupId ?? ""} onChange={event => select("group_id", event.target.value)}>
          <option value="">All saved words</option>
          {(notebooks.data ?? []).map(notebook => <option key={notebook.id} value={notebook.id}>{notebook.name}</option>)}
          {groupId && !notebooks.data?.some(notebook => notebook.id === groupId) ? <option value={groupId}>Current notebook</option> : null}
        </select>
      </label> : null}
    </div>
    {mode !== "grammar" && (profile.isError || notebooks.isError) ? <div role="alert" className="row">
      <p>Notebooks could not be loaded.</p>
      <button className="btn secondary small" onClick={() => { void profile.refetch(); void notebooks.refetch(); }}>Retry notebooks</button>
    </div> : null}
    {mode !== "grammar" && groupId ? <Link className="small" to={`/words/lists/${encodeURIComponent(groupId)}`}>Back to notebook</Link> : null}
    <div id="review-panel" role="tabpanel" aria-labelledby={`review-tab-${mode}`}>
      {mode === "grammar" ? <GrammarReview key={`${language}:${profile.data?.support_language}`} scope={`${language}:${profile.data?.support_language}`} /> : mode === "familiarize" ? <FamiliarizationCards key={groupId ?? "all"} language={language} groupId={groupId} /> :
        <QuickReviewSession key={groupId ?? "all"} groupId={groupId} />}
    </div>
  </section>;
}

function QuickReviewSession({ groupId }: { groupId?: string }) {
  const { learningSession } = useContainer();
  const [completed, setCompleted] = useState(0);
  const lastCompleted = useRef<string | null>(null);
  const runner = useSessionRunner({
    key: `quick-review:${groupId ?? "all"}`,
    start: async () => {
      const started = await learningSession.startQuickReview(groupId);
      if (started.session_id === lastCompleted.current) {
        throw new ApiError("parse", null, { message: "The server repeated a completed review batch." });
      }
      return started;
    },
    next: (sessionId) => learningSession.nextQuickReview(sessionId),
  });
  const { state, busy, dispatch } = runner;
  useEffect(() => {
    if (state.phase !== "completed" || !state.sessionId || lastCompleted.current === state.sessionId) return;
    lastCompleted.current = state.sessionId;
    setCompleted(count => count + state.completedCount);
    dispatch({ type: "START" });
  }, [state.phase, state.sessionId, state.completedCount, dispatch]);
  const exhausted = completed > 0 && state.phase === "failure" && state.error?.code === "quick_review_empty";
  const activity = state.phase === "ready" ? state.activity : null;

  return (
    <div className="stack review-session">
      <p className="small muted" role="status">{completed + state.completedCount} cards completed</p>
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

      {exhausted ? (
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

      {!exhausted ? <SessionErrorCard
        state={state}
        exit={{ to: "/home", label: "Home" }}
        onRestart={() => runner.dispatch({ type: "START" })}
        onContinue={() => void runner.continueNext()}
        onRetrySubmission={() => void runner.retrySubmission()}
      /> : null}
    </div>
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
