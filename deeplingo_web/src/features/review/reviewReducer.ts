import type { AssessmentFeedback, AttemptReceipt, ParsedActivity } from "../shared/activities/activityModels";
import { parseActivityResult } from "../shared/activities/activityModels";
import type { ReviewQueuePreview, ReviewSessionState } from "../../lib/api/dto";

export type ReviewPhase =
  | "checking"
  | "nothingDue"
  | "starting"
  | "loadingActivity"
  | "ready"
  | "submittingAttempt"
  | "assessing"
  | "feedback"
  | "loadingNext"
  | "completed"
  | "materializationFailed"
  | "failure";

export interface ReviewError {
  scope: "start" | "next" | "attempt" | "assessment" | "unsupported";
  message: string;
  retryable: boolean;
}

export interface ReviewState {
  phase: ReviewPhase;
  sessionId: string | null;
  progress: ReviewSessionState["progress"] | null;
  activity: ParsedActivity | null;
  attempt: AttemptReceipt | null;
  feedback: AssessmentFeedback | null;
  ambiguousAttemptActivityId: string | null;
  error: ReviewError | null;
  queuePreview: ReviewQueuePreview | null;
}

export type ReviewEvent =
  | { type: "CHECK_QUEUE" }
  | { type: "QUEUE_SUCCEEDED"; preview: ReviewQueuePreview }
  | { type: "QUEUE_EMPTY" }
  | { type: "QUEUE_FAILED"; error: ReviewError }
  | { type: "START_SESSION" }
  | { type: "START_SUCCEEDED"; state: ReviewSessionState }
  | { type: "START_FAILED"; error: ReviewError }
  | { type: "LOAD_NEXT" }
  | { type: "NEXT_SUCCEEDED"; state: ReviewSessionState; activity?: ParsedActivity | null }
  | { type: "NEXT_FAILED"; error: ReviewError }
  | { type: "SUBMIT_ATTEMPT" }
  | { type: "ATTEMPT_SUCCEEDED"; receipt: AttemptReceipt }
  | { type: "RESTORE_PENDING"; activity: ParsedActivity; receipt: AttemptReceipt; sessionId: string }
  | { type: "ATTEMPT_AMBIGUOUS" }
  | { type: "ATTEMPT_FAILED"; error: ReviewError }
  | { type: "ASSESS" }
  | { type: "ASSESSMENT_SUCCEEDED"; feedback: AssessmentFeedback }
  | { type: "ASSESSMENT_FAILED"; error: ReviewError }
  | { type: "CONTINUE" }
  | { type: "RESET" };

export const initialReviewState: ReviewState = {
  phase: "checking",
  sessionId: null,
  progress: null,
  activity: null,
  attempt: null,
  feedback: null,
  ambiguousAttemptActivityId: null,
  error: null,
  queuePreview: null,
};

export function reviewReducer(state: ReviewState, event: ReviewEvent): ReviewState {
  switch (event.type) {
    case "CHECK_QUEUE":
      return { ...state, phase: "checking", error: null };
    case "QUEUE_SUCCEEDED":
      return { ...state, phase: "starting", queuePreview: event.preview };
    case "QUEUE_EMPTY":
      return { ...state, phase: "nothingDue", queuePreview: null };
    case "QUEUE_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "START_SESSION":
      return { ...state, phase: "starting", error: null };
    case "START_SUCCEEDED":
      return applySnapshot(state, event.state, { starting: true });
    case "START_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "LOAD_NEXT":
      return { ...state, phase: "loadingActivity", feedback: null, attempt: null, error: null };
    case "NEXT_SUCCEEDED":
      return applySnapshot(state, event.state, { activity: event.activity });
    case "NEXT_FAILED":
      return { ...state, phase: "failure", error: event.error };
    case "SUBMIT_ATTEMPT":
      return { ...state, phase: "submittingAttempt", error: null };
    case "RESTORE_PENDING":
      return { ...state, phase: "assessing", activity: event.activity, attempt: event.receipt, sessionId: event.sessionId, error: null, ambiguousAttemptActivityId: null };
    case "ATTEMPT_SUCCEEDED":
      return { ...state, phase: "assessing", attempt: event.receipt };
    case "ATTEMPT_AMBIGUOUS":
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
      return { ...initialReviewState };
    default:
      return state;
  }
}

function applySnapshot(
  state: ReviewState,
  snapshot: ReviewSessionState,
  extra: { starting?: boolean; activity?: ParsedActivity | null },
): ReviewState {
  if (snapshot.status === "nothing_due") {
    return { ...state, phase: "nothingDue", sessionId: null, queuePreview: null };
  }
  if (snapshot.status === "completed") {
    return {
      ...state,
      phase: "completed",
      sessionId: snapshot.session?.id ?? state.sessionId,
      progress: snapshot.progress,
      activity: null,
    };
  }
  if (snapshot.status === "materialization_failed") {
    return {
      ...state,
      phase: "materializationFailed",
      sessionId: snapshot.session?.id ?? state.sessionId,
      progress: snapshot.progress,
    };
  }
  // active
  const activity =
    extra.activity !== undefined
      ? extra.activity
      : parseCurrent(snapshot.current_activity);
  if (activity === null || activity.payload.kind === "unknown") {
    return {
      ...state,
      phase: "failure",
      sessionId: snapshot.session?.id ?? state.sessionId,
      progress: snapshot.progress,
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
    sessionId: snapshot.session?.id ?? state.sessionId,
    progress: snapshot.progress,
    activity,
    attempt: null,
    feedback: null,
    error: null,
    queuePreview: null,
  };
}

function parseCurrent(raw: ReviewSessionState["current_activity"]): ParsedActivity | null {
  if (!raw) return null;
  return parseActivityResult(raw);
}
