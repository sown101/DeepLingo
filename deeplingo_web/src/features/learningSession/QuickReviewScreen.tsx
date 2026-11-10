import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { ClozeRenderer, McqRenderer } from "../shared/activities/ActivityRenderers";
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
import { T, useT, tr } from "../../i18n/i18n";
import "./review.css";
import { Icon } from "../../design/Icon";
import { Mascot } from "../../design/Mascot";

// Each study mode is its own screen, opened from a word set; grammar is opened from the notebook shelf.
// Familiarize reads existing words/examples. Learn and Fill in the blank use stored questions and the
// answer pipeline; only the server chooses questions, grades answers and changes the review schedule.
export function QuickReviewScreen() {
  const t = useT();
  const [params] = useSearchParams();
  const { onboarding } = useContainer();
  const groupId = params.get("group_id") || undefined;
  const grammar = params.get("mode") === "grammar";
  const flashcards = !grammar && params.get("mode") === "familiarize";
  const questionType = params.get("question_type") === "cloze" ? "cloze" : "mcq";
  const conceptIds = params.getAll("concept_ids");
  const clozeNext = questionType === "mcq" && params.get("then") === "cloze" ? clozeHref(params) : null;
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profile.data?.learning_language ?? undefined;
  const title = grammar ? "Grammar" : flashcards ? "Flashcards" : questionType === "cloze" ? "Fill in the blank" : "Learn";
  const back = grammar ? { to: "/words/lists", label: "Back to notebooks" }
    : groupId ? { to: `/words/lists/${encodeURIComponent(groupId)}`, label: "Back to notebook" } : { to: "/words", label: "Back to all words" };
  return <section className={`stack session-screen review-screen${flashcards ? " review-screen--cards" : ""}`}>
    <div className="page-head page-head--back">
      <Link className="dl-icon-btn" to={back.to} aria-label={t(back.label)} title={t(back.label)}><Icon name="back" /></Link>
      <h1><T>{title}</T></h1>
    </div>
    {profile.isError ? <div role="alert" className="row">
      <p><T>Notebooks could not be loaded.</T></p>
      <button className="btn secondary small" onClick={() => void profile.refetch()}><T>Retry notebooks</T></button>
    </div> : null}
    <div>
      {!grammar && !flashcards && questionType === "cloze" && language?.split("-")[0] === "zh"
        ? <p className="small muted">{t("Chinese: type Chinese characters, not pinyin.")}</p> : null}
      {grammar ? <GrammarReview key={`${language}:${profile.data?.support_language}`} scope={`${language}:${profile.data?.support_language}`} /> : flashcards ? <FamiliarizationCards key={groupId ?? "all"} language={language} groupId={groupId} /> :
        <QuickReviewSession key={`${groupId ?? "all"}:${questionType}:${conceptIds.join(",")}`} groupId={groupId} questionType={questionType} conceptIds={conceptIds} clozeNext={clozeNext} />}
    </div>
  </section>;
}

function clozeHref(params: URLSearchParams): string {
  const next = new URLSearchParams(params);
  next.delete("then");
  next.set("question_type", "cloze");
  return `/review/quick?${next}`;
}

function QuickReviewSession({ groupId, questionType, conceptIds, clozeNext = null }: { groupId?: string; questionType: "mcq" | "cloze"; conceptIds: string[]; clozeNext?: string | null }) {
  const { learningSession } = useContainer();
  const [completed, setCompleted] = useState(0);
  const lastCompleted = useRef<string | null>(null);
  const runner = useSessionRunner({
    key: `quick-review:${groupId ?? "all"}:${questionType}:${conceptIds.join(",")}`,
    start: async () => {
      const started = await (conceptIds.length ? learningSession.startQuickReview(groupId, questionType, conceptIds)
        : questionType === "cloze" ? learningSession.startQuickReview(groupId, questionType) : learningSession.startQuickReview(groupId));
      if (started.session_id === lastCompleted.current) {
        throw new ApiError("parse", null, { message: "The server repeated a completed review batch." });
      }
      return started;
    },
    next: (sessionId) => learningSession.nextQuickReview(sessionId),
  });
  const { state, busy, dispatch } = runner;
  const feedbackAnchor = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (state.phase === "feedback") feedbackAnchor.current?.scrollIntoView?.({ block: "end", behavior: "auto" });
  }, [state.phase]);
  useEffect(() => {
    if (state.phase !== "completed" || !state.sessionId || lastCompleted.current === state.sessionId) return;
    lastCompleted.current = state.sessionId;
    setCompleted(count => count + state.completedCount);
    dispatch({ type: "START" });
  }, [state.phase, state.sessionId, state.completedCount, dispatch]);
  const noWords = state.phase === "failure" && state.error?.code === "quick_review_empty";
  const exhausted = completed > 0 && noWords;
  const activity = state.phase === "ready" || state.phase === "submitting" || state.phase === "feedback" ? state.activity : null;

  return (
    <div className="stack review-session">
      <p className="small muted" role="status">{completed + state.completedCount} <T>cards completed</T></p>
      <SessionProgress state={state} />
      <SessionStatus state={state} />

      {activity?.payload.kind === "mcq" || activity?.payload.kind === "cloze" ? (
        <div className="card activity-card" key={activity.sessionActivityId} data-result={state.phase === "feedback" ? state.feedback?.correct ? "correct" : "incorrect" : undefined}>
          {activity.payload.kind === "cloze"
            ? <ClozeRenderer key={activity.sessionActivityId} activity={activity} busy={busy} feedback={state.phase === "feedback" ? state.feedback : null}
                onSubmit={answer => void runner.submit(activity, answer)} />
            : <McqRenderer activity={activity} busy={busy} feedback={state.phase === "feedback" ? state.feedback : null} onSubmit={(answer) => void runner.submit(activity, answer)} />}
          {state.phase !== "feedback" ? <QuickReviewActions
            activity={activity}
            busy={busy}
            onSkip={() => void runner.runThenContinue(
              (sessionId) => learningSession.skipQuickReviewItem(sessionId, activity.sessionActivityId),
              tr("We could not remove this word. Please try again."),
            )}
          /> : null}
        </div>
      ) : activity ? (
        // Only stored choice and cloze questions are answered here.
        <UnknownActivityCard activity={activity} onContinue={() => void runner.continueNext()} />
      ) : null}

      {state.phase === "feedback" && state.feedback ? (
        <div ref={feedbackAnchor} className="review-feedback-wrap"><FeedbackCard feedback={state.feedback} onContinue={() => void runner.continueNext()} busy={busy} /></div>
      ) : null}

      {exhausted ? (
        <div className="card complete-card" aria-live="polite">
          <h2><T>Quick review done</T></h2>
          {clozeNext ? <Link className="btn primary" to={clozeNext}><T>Continue with Fill in the blank</T></Link> : null}
        </div>
      ) : null}

      {noWords && !exhausted ? (
        <div className="card empty-state" role="alert">
          <Mascot state="listen" />
          <p>{questionType === "cloze" ? <T>Your words have no sentence to fill in yet.</T> : <T>Nothing to review right now.</T>}</p>
          {clozeNext ? <Link className="btn primary" to={clozeNext}><T>Continue with Fill in the blank</T></Link> : null}
        </div>
      ) : null}

      {!noWords ? <SessionErrorCard
        state={state}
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
          <T>See context</T>
        </Link>
      ) : context?.kind === "example" ? (
        <span className="muted small"><T>From</T> {EXAMPLE_SOURCE[context.source_kind] ? <T>{EXAMPLE_SOURCE[context.source_kind]}</T> : <T>an example sentence</T>}</span>
      ) : (
        <span />
      )}
      <button type="button" className="btn ghost small" onClick={onSkip} disabled={busy}>
        <T>Remove this word from Quick review</T>
      </button>
    </div>
  );
}
