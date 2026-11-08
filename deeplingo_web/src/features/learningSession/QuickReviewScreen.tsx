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
import { SelectField, SegmentedControl } from "../../design/Controls";
import { Icon } from "../../design/Icon";

// Familiarize reads existing words/examples. Review uses stored choice/cloze questions and the answer pipeline;
// only the server chooses questions, grades answers and changes the review schedule.
export function QuickReviewScreen() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const { onboarding, lists } = useContainer();
  const groupId = params.get("group_id") || undefined;
  const grammar = params.get("mode") === "grammar";
  const mode = params.get("mode") === "familiarize" ? "familiarize" : "review";
  const questionType = params.get("question_type") === "cloze" ? "cloze" : "mcq";
  const flashcards = !grammar && mode === "familiarize";
  const tab = grammar ? "grammar" : questionType;
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profile.data?.learning_language ?? undefined;
  const notebooks = useQuery({ queryKey: ["word-lists", language], queryFn: () => lists.list(language), enabled: !!language && !grammar && !flashcards });
  function select(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next);
  }
  function openTab(value: string) {
    const next = new URLSearchParams(params);
    next.set("mode", value === "mcq" || value === "cloze" ? "review" : value);
    if (value === "cloze") next.set("question_type", "cloze"); else next.delete("question_type");
    setParams(next);
  }
  return <section className={`stack session-screen review-screen${flashcards ? " review-screen--cards" : ""}`}>
    {/* A study mode of one set (a notebook or all words): its back button returns to that set. */}
    <div className="page-head page-head--back">
      <Link className="dl-icon-btn" to={groupId ? `/words/lists/${encodeURIComponent(groupId)}` : "/words"}
        aria-label={t(groupId ? "Back to notebook" : "Back to all words")} title={t(groupId ? "Back to notebook" : "Back to all words")}><Icon name="back" /></Link>
      <h1>{flashcards ? <T>Flashcards</T> : <T>Learn</T>}</h1>
    </div>
    {flashcards ? null : <div className="review-controls">
      <SegmentedControl label={t("Review mode")} value={tab} onChange={openTab}
        idPrefix="review-tab" panelId={() => "review-panel"}
        items={[{ value: "mcq", label: t("Choose an answer") },
          { value: "cloze", label: t("Fill in the blank") }, { value: "grammar", label: t("Grammar") }]} />
      {grammar ? null : <SelectField id="review-notebook" label={t("Notebook")} value={groupId ?? ""} onChange={event => select("group_id", event.target.value)}>
        <option value="">{t("All saved words")}</option>
        {(notebooks.data ?? []).map(notebook => <option key={notebook.id} value={notebook.id}>{notebook.name}</option>)}
        {groupId && !notebooks.data?.some(notebook => notebook.id === groupId) ? <option value={groupId}>{t("Current notebook")}</option> : null}
      </SelectField>}
    </div>}
    {!grammar && (profile.isError || notebooks.isError) ? <div role="alert" className="row">
      <p><T>Notebooks could not be loaded.</T></p>
      <button className="btn secondary small" onClick={() => { void profile.refetch(); void notebooks.refetch(); }}><T>Retry notebooks</T></button>
    </div> : null}
    <div id="review-panel" {...(flashcards ? {} : { role: "tabpanel", "aria-labelledby": `review-tab-${tab}` })}>
      {tab === "cloze" && language?.split("-")[0] === "zh"
        ? <p className="small muted">{t("Chinese: type Chinese characters, not pinyin.")}</p> : null}
      {grammar ? <GrammarReview key={`${language}:${profile.data?.support_language}`} scope={`${language}:${profile.data?.support_language}`} /> : mode === "familiarize" ? <FamiliarizationCards key={groupId ?? "all"} language={language} groupId={groupId} /> :
        <QuickReviewSession key={`${groupId ?? "all"}:${questionType}`} groupId={groupId} questionType={questionType} />}
    </div>
  </section>;
}

function QuickReviewSession({ groupId, questionType }: { groupId?: string; questionType: "mcq" | "cloze" }) {
  const { learningSession } = useContainer();
  const [completed, setCompleted] = useState(0);
  const lastCompleted = useRef<string | null>(null);
  const runner = useSessionRunner({
    key: `quick-review:${groupId ?? "all"}:${questionType}`,
    start: async () => {
      const started = await (questionType === "cloze"
        ? learningSession.startQuickReview(groupId, questionType) : learningSession.startQuickReview(groupId));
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
  const exhausted = completed > 0 && state.phase === "failure" && state.error?.code === "quick_review_empty";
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
        </div>
      ) : null}

      {!exhausted ? <SessionErrorCard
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
