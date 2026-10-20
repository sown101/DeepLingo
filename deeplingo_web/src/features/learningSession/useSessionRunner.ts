import { useEffect, useReducer, useRef } from "react";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { VideoLearningSessionNext, VideoLearningSessionStart } from "../../lib/api/dto";
import { initialLearningSessionState, learningSessionReducer } from "./learningSessionReducer";
import type { ActivityAnswer, ParsedActivity } from "../shared/activities/activityModels";
import { isActivityClosed } from "../shared/activities/activityAttemptApi";
import { attemptError, assessmentError, nextError, startError } from "./sessionParts";

export interface SessionSource {
  // A new key starts a new run (another word, video or occurrence).
  key: string;
  start: () => Promise<VideoLearningSessionStart>;
  next: (sessionId: string) => Promise<{ state: VideoLearningSessionNext; activity: ParsedActivity | null }>;
}

// One server-graded session run, shared by every session screen: start or resume, settle a pending
// answer, submit and assess, reuse the same Attempt on retry, and load the next question. Durable
// original-command recovery is owned by the shared Attempt adapter; this hook only orchestrates it.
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
        if (await recoverAndAssess().catch((error) => { if (isActivityClosed(error)) return false; throw error; })) return;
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

  async function submit(activity: ParsedActivity, answer: ActivityAnswer) {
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

  const busy = state.phase === "submittingAttempt" || state.phase === "assessing" || state.phase === "loadingNext";
  return { state, dispatch, busy, submit, retrySubmission, retryAssessment, continueNext, runThenContinue };
}

function isAmbiguous(error: unknown): boolean {
  // Ambiguous outcome: network/timeout failure on the Attempt POST. The
  // request may or may not have committed; blind resubmission is forbidden.
  return error instanceof ApiError && (error.kind === "network" || error.kind === "timeout");
}
