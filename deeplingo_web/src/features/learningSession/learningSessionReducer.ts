import type { AssessmentFeedback, AttemptReceipt, ParsedActivity } from "../shared/activities/activityModels";
import type { VideoLearningSessionNext } from "../../lib/api/dto";

export type LearningSessionPhase =
  | "starting"
  | "loadingActivity"
  | "ready"
  | "submittingAttempt"
  | "assessing"
  | "feedback"
  | "loadingNext"
  | "completed"
  | "failure";

export interface LearningSessionError {
  scope:
    | "start"
    | "next"
    | "attempt"
    | "assessment"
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
  attempt: AttemptReceipt | null;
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
  | { type: "SUBMIT_ATTEMPT" }
  | { type: "ATTEMPT_SUCCEEDED"; receipt: AttemptReceipt }
  | { type: "RESTORE_PENDING"; activity: ParsedActivity; receipt: AttemptReceipt; sessionId: string }
  | { type: "ATTEMPT_AMBIGUOUS" }
  | { type: "ATTEMPT_FAILED"; error: LearningSessionError }
  | { type: "ASSESS" }
  | { type: "ASSESSMENT_SUCCEEDED"; feedback: AssessmentFeedback }
  | { type: "ASSESSMENT_FAILED"; error: LearningSessionError }
  | { type: "CONTINUE" }
  | { type: "RESET" };

export const initialLearningSessionState: LearningSessionState = {
  phase: "starting",
  sessionId: null,
  libraryItemId: null,
  activity: null,
  activityCount: 0,
  completedCount: 0,
  attempt: null,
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
      return { ...state, phase: "loadingActivity", feedback: null, attempt: null, error: null };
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
            message: "This activity could not be prepared. You can retry.",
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
            message: "This activity type is not supported on Web yet.",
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
        attempt: null,
        feedback: null,
        error: null,
      };
    }
    case "NEXT_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "SUBMIT_ATTEMPT":
      return { ...state, phase: "submittingAttempt", error: null };
    case "RESTORE_PENDING":
      return { ...state, phase: "assessing", activity: event.activity, attempt: event.receipt, sessionId: event.sessionId, error: null, ambiguousAttemptActivityId: null };
    case "ATTEMPT_SUCCEEDED":
      return { ...state, phase: "assessing", attempt: event.receipt };
    case "ATTEMPT_AMBIGUOUS":
      // Durable transport state owns recovery; retry uses the ORIGINAL UUID/payload.
      return {
        ...state,
        phase: "failure",
        ambiguousAttemptActivityId: state.activity?.sessionActivityId ?? null,
        error: {
          scope: "attempt",
          message:
            "We could not confirm your answer was received. Your original submission is saved locally. " +
            "Retry submission to reconcile it safely; do not enter a replacement answer.",
          retryable: true,
        },
      };
    case "ATTEMPT_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "ASSESS":
      return { ...state, phase: "assessing", error: null };
    case "ASSESSMENT_SUCCEEDED":
      return { ...state, phase: "feedback", feedback: event.feedback };
    case "ASSESSMENT_FAILED":
      return {
        ...state,
        phase: "failure",
        error: {
          scope: "assessment",
          message: "Your answer was saved but assessment failed. You can retry assessment.",
          retryable: true,
        },
      };
    case "CONTINUE":
      return { ...state, phase: "loadingNext", feedback: null, attempt: null };
    case "RESET":
      return { ...initialLearningSessionState };
    default:
      return state;
  }
}

// Assessment retry must reuse the SAME attempt ID; a missing attempt means the
// failure happened before/at attempt creation, not during assessment.
export function canRetryAssessment(state: LearningSessionState): boolean {
  return state.attempt !== null && state.phase === "failure" && state.error?.scope === "assessment";
}
