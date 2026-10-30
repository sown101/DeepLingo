import { useEffect, useReducer, useRef } from "react";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { VideoLearningSessionNext, VideoLearningSessionStart } from "../../lib/api/dto";
import { initialLearningSessionState, learningSessionReducer } from "./learningSessionReducer";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";
import { isActivityFinished } from "../shared/activities/activityAttemptApi";
import { answerError, nextError, startError } from "./sessionParts";
import { tr } from "../../i18n/i18n";

export interface SessionSource {
  // A new key starts a new run (another word, video or occurrence).
  key: string;
  start: () => Promise<VideoLearningSessionStart>;
  next: (sessionId: string) => Promise<{ state: VideoLearningSessionNext; activity: ParsedActivity | null }>;
}

// One server-graded session run, shared by every session screen: start or resume, settle a pending
// answer, submit it (the server grades it in the same step), resend the same submission on retry, and load the
// next question. Durable original-command recovery is owned by the shared answer adapter; this hook only orchestrates it.
export function useSessionRunner(source: SessionSource, libraryItemId = "") {
  const { learningSession } = useContainer();
  const [state, dispatch] = useReducer(learningSessionReducer, {
    ...initialLearningSessionState,
    libraryItemId,
  });
  const sourceRef = useRef(source);
  sourceRef.current = source;

  // Refs guard against duplicate in-flight submissions and StrictMode double effects.
  const inFlight = useRef(false);
  const startGenerationRef = useRef(0);

  useEffect(() => {
    if (state.phase !== "starting") return;
    const generation = ++startGenerationRef.current;
    inFlight.current = true;
    sourceRef.current.start()
      .then(async (start) => {
        if (generation !== startGenerationRef.current) return;
        dispatch({
          type: "START_SUCCEEDED",
          sessionId: start.session_id,
          activityCount: start.activity_count,
        });
        // A25: a pending answer to a question closed meanwhile is dropped; load the next one.
        if (await recoverPending().catch((error) => { if (isActivityFinished(error)) return false; throw error; })) return;
        if (generation !== startGenerationRef.current) return;
        dispatch({ type: "LOAD_NEXT" });
        return sourceRef.current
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
  }, [state.phase, source.key, learningSession]); // the latest start/next are read from sourceRef

  async function recoverPending() {
    const recovered = await learningSession.attempts.recoverPending?.();
    if (!recovered) return false;
    dispatch({ type: "RESTORE_PENDING", ...recovered });
    return true;
  }

  async function retrySubmission() {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      if (!await recoverPending()) {
        dispatch({ type: "ANSWER_FAILED", error: { scope: "answer", message: tr("No durable pending submission is available. Reload to read server state; do not replace an unknown submission."), retryable: false } });
      }
    }
    catch (error) {
      if (isActivityFinished(error)) {
        inFlight.current = false;
        await continueNext();
        return;
      }
      dispatch({ type: "ANSWER_FAILED", error: { scope: "answer", message: tr("Pending answer could not be reconciled. It has not been replaced."), retryable: !(error instanceof ApiError && error.kind === "conflict") } });
    } finally { inFlight.current = false; }
  }

  async function submit(activity: ParsedActivity, answer: ActivityAnswer) {
    if (inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "SUBMIT_ANSWER" });
    try {
      const feedback = await learningSession.attempts.submitAnswer(activity.sessionActivityId, answer);
      dispatch({ type: "ANSWER_GRADED", feedback });
    } catch (error) {
      if (isAmbiguous(error)) {
        dispatch({ type: "ANSWER_AMBIGUOUS" });
        return;
      }
      if (isActivityFinished(error)) {
        // A25: the question was closed ("Bỏ mục này") or already answered; move on.
        inFlight.current = false;
        await continueNext();
        return;
      }
      dispatch({ type: "ANSWER_FAILED", error: { ...answerError(error), retryable: !(error instanceof ApiError && error.kind === "conflict") } });
    } finally {
      inFlight.current = false;
    }
  }

  async function continueNext() {
    if (!state.sessionId || inFlight.current) return;
    inFlight.current = true;
    dispatch({ type: "CONTINUE" });
    try {
      const result = await sourceRef.current.next(state.sessionId);
      dispatch({ type: "NEXT_SUCCEEDED", next: result.state, activity: result.activity });
    } catch (error) {
      dispatch({ type: "NEXT_FAILED", error: nextError(error) });
    } finally {
      inFlight.current = false;
    }
  }

  // A server command on the open session that is not an answer (e.g. "Bỏ mục này"), then the next question.
  async function runThenContinue(command: (sessionId: string) => Promise<unknown>, failureMessage: string) {
    if (!state.sessionId || inFlight.current) return;
    inFlight.current = true;
    try {
      await command(state.sessionId);
    } catch {
      inFlight.current = false;
      dispatch({ type: "NEXT_FAILED", error: { scope: "next", message: failureMessage, retryable: true } });
      return;
    }
    inFlight.current = false;
    await continueNext();
  }

  const busy = state.phase === "submitting" || state.phase === "loadingNext";
  return { state, dispatch, busy, submit, retrySubmission, continueNext, runThenContinue };
}

function isAmbiguous(error: unknown): boolean {
  // Ambiguous outcome: network/timeout failure on the answer POST. The
  // request may or may not have committed; blind resubmission is forbidden.
  return error instanceof ApiError && (error.kind === "network" || error.kind === "timeout");
}
