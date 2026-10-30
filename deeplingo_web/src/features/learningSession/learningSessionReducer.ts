import type { AssessmentFeedback, ParsedActivity } from "../shared/activities/activityModels";
import type { VideoLearningSessionNext } from "../../lib/api/dto";
import { tr } from "../../i18n/i18n";

export type LearningSessionPhase =
  | "starting"
  | "loadingActivity"
  | "ready"
  | "submitting"
  | "feedback"
  | "loadingNext"
  | "completed"
  | "failure";

export interface LearningSessionError {
  scope:
    | "start"
    | "next"
    | "answer"
    | "materialization"
    | "unsupported";
  message: string;
  retryable: boolean;
  code?: string;
}

export interface LearningSessionState {
  phase: LearningSessionPhase;
  sessionId: string | null;
  libraryItemId: string | null;
  activity: ParsedActivity | null;
  activityCount: number;
  completedCount: number;
  feedback: AssessmentFeedback | null;
  // Presentation marker only. The adapter persists/reconciles the original key;
  // blind resubmission with a new key remains forbidden.
  ambiguousAttemptActivityId: string | null;
  error: LearningSessionError | null;
  startGeneration: number;
  // Known checks only: the server's decision once the check is complete.
  known: boolean | null;
}

export type LearningSessionEvent =
  | { type: "START" }
  | { type: "START_SUCCEEDED"; sessionId: string; activityCount: number }
  | { type: "START_FAILED"; error: LearningSessionError }
  | { type: "LOAD_NEXT" }
  | { type: "NEXT_SUCCEEDED"; next: VideoLearningSessionNext; activity: ParsedActivity | null }
  | { type: "NEXT_FAILED"; error: LearningSessionError }
  | { type: "SUBMIT_ANSWER" }
  | { type: "RESTORE_PENDING"; activity: ParsedActivity; feedback: AssessmentFeedback; sessionId: string }
  | { type: "ANSWER_AMBIGUOUS" }
  | { type: "ANSWER_FAILED"; error: LearningSessionError }
  | { type: "ANSWER_GRADED"; feedback: AssessmentFeedback }
  | { type: "CONTINUE" }
  | { type: "RESET" };

export const initialLearningSessionState: LearningSessionState = {
  phase: "starting",
  sessionId: null,
  libraryItemId: null,
  activity: null,
  activityCount: 0,
  completedCount: 0,
  feedback: null,
  ambiguousAttemptActivityId: null,
  known: null,
  error: null,
  startGeneration: 0,
};

export function learningSessionReducer(
  state: LearningSessionState,
  event: LearningSessionEvent,
): LearningSessionState {
  switch (event.type) {
    case "START":
      return {
        ...initialLearningSessionState,
        phase: "starting",
        libraryItemId: state.libraryItemId,
        startGeneration: state.startGeneration + 1,
      };
    case "START_SUCCEEDED":
      return {
        ...state,
        phase: "loadingActivity",
        sessionId: event.sessionId,
        activityCount: event.activityCount,
        error: null,
      };
    case "START_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "LOAD_NEXT":
      return { ...state, phase: "loadingActivity", feedback: null, error: null };
    case "NEXT_SUCCEEDED": {
      if (
        (state.sessionId !== null && event.next.session_id !== state.sessionId) ||
        (event.next.status === "completed" &&
          (event.next.current_activity !== null || event.next.completed_count !== event.next.activity_count))
      ) {
        return { ...state, phase: "failure", activity: null, error: { scope: "next", message: "The server returned an inconsistent practice state. Retry loading.", retryable: true } };
      }
      if (event.next.status === "materialization_failed") {
        return {
          ...state,
          phase: "failure",
          activity: null,
          activityCount: event.next.activity_count,
          completedCount: event.next.completed_count,
          error: {
            scope: "materialization",
            message: tr("This activity could not be prepared. You can retry."),
            retryable: true,
          },
        };
      }
      if (event.next.status === "completed") {
        return {
          ...state,
          phase: "completed",
          activity: null,
          activityCount: event.next.activity_count,
          completedCount: event.next.completed_count,
          known: event.next.known ?? null,
          error: null,
        };
      }
      if (event.next.status !== "active" || event.next.current_activity === null || event.activity === null) {
        return {
          ...state, phase: "failure", activity: null,
          activityCount: event.next.activity_count, completedCount: event.next.completed_count,
          error: { scope: "next", message: "No executable activity is available yet. Retry loading from the server.", retryable: true },
        };
      }
      if (event.activity === null || event.activity.payload.kind === "unknown") {
        return {
          ...state,
          phase: "failure",
          activityCount: event.next.activity_count,
          completedCount: event.next.completed_count,
          error: {
            scope: "unsupported",
            message: tr("This activity type is not supported on Web yet."),
            retryable: false,
          },
        };
      }
      return {
        ...state,
        phase: "ready",
        activity: event.activity,
        activityCount: event.next.activity_count,
        completedCount: event.next.completed_count,
        feedback: null,
        error: null,
      };
    }
    case "NEXT_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "SUBMIT_ANSWER":
      return { ...state, phase: "submitting", error: null };
    case "RESTORE_PENDING":
      return { ...state, phase: "feedback", activity: event.activity, feedback: event.feedback, sessionId: event.sessionId, error: null, ambiguousAttemptActivityId: null };
    case "ANSWER_AMBIGUOUS":
      // Durable transport state owns recovery; retry uses the ORIGINAL UUID/payload.
      return {
        ...state,
        phase: "failure",
        ambiguousAttemptActivityId: state.activity?.sessionActivityId ?? null,
        error: {
          scope: "answer",
          message: tr("We could not confirm your answer was received. Your original submission is saved locally. Retry submission to reconcile it safely; do not enter a replacement answer."),
          retryable: true,
        },
      };
    case "ANSWER_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "ANSWER_GRADED":
      return { ...state, phase: "feedback", feedback: event.feedback };
    case "CONTINUE":
      return { ...state, phase: "loadingNext", feedback: null };
    case "RESET":
      return { ...initialLearningSessionState };
    default:
      return state;
  }
}
