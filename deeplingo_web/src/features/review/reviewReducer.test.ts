import { describe, expect, it } from "vitest";
import { initialReviewState, reviewReducer } from "./reviewReducer";
import type { ParsedActivity } from "../shared/activities/activityModels";
import type { ReviewSessionState } from "../../lib/api/dto";
import { ids } from "../../contracts/backendV1Fixtures";

function mcqActivity(): ParsedActivity {
  return {
    sessionActivityId: ids.sessionActivity,
    activityType: "mcq",
    languageCode: "en",
    learningObjectId: null,
    payload: { kind: "mcq", execution: { question: "What does 'put it off' mean?", options: ["a", "b", "c", "d"] } },
  };
}

function activeSnapshot(activity: ParsedActivity | null, completed = 0): ReviewSessionState {
  return {
    status: "active",
    session: { id: ids.session },
    progress: { total: 3, completed, pending: 1, ready: 1, failed: 0, remaining: 3 - completed, current_position: completed + 1 },
    current_activity: activity
      ? {
          status: "ready",
          activity: {
            session_activity_id: activity.sessionActivityId,
            activity_type: activity.activityType as never,
            learning_object_id: null,
            language_code: "en",
            execution: activity.payload.kind === "mcq" ? activity.payload.execution : {},
          },
          reason: null,
          metadata: {},
        }
      : null,
  };
}

describe("Review orchestration", () => {
  it("empty queue surfaces nothingDue without starting a session", () => {
    const state = reviewReducer({ ...initialReviewState, phase: "checking" }, { type: "QUEUE_EMPTY" });
    expect(state.phase).toBe("nothingDue");
    expect(state.sessionId).toBeNull();
  });

  it("queue preview then start -> active snapshot renders shared renderer state", () => {
    let state = reviewReducer(initialReviewState, {
      type: "QUEUE_SUCCEEDED",
      preview: { available_count: 2, due_count: 1, overdue_count: 0, new_count: 1 },
    });
    expect(state.phase).toBe("starting");
    state = reviewReducer(state, { type: "START_SUCCEEDED", state: activeSnapshot(mcqActivity()) });
    expect(state.phase).toBe("ready");
    expect(state.activity?.payload.kind).toBe("mcq");
    expect(state.sessionId).toBe(ids.session);
  });

  it("reducer parses current_activity itself when screen passes none (shared model)", () => {
    const state = reviewReducer(initialReviewState, {
      type: "NEXT_SUCCEEDED",
      state: activeSnapshot(mcqActivity()),
    });
    expect(state.phase).toBe("ready");
    expect(state.activity?.payload.kind).toBe("mcq");
  });

  it("server-reported completion ends the review session", () => {
    let state = reviewReducer(initialReviewState, {
      type: "START_SUCCEEDED",
      state: activeSnapshot(mcqActivity()),
    });
    state = reviewReducer(state, {
      type: "NEXT_SUCCEEDED",
      state: {
        status: "completed",
        session: { id: ids.session },
        progress: { total: 3, completed: 3, pending: 0, ready: 0, failed: 0, remaining: 0, current_position: null },
        current_activity: null,
      },
    });
    expect(state.phase).toBe("completed");
  });

  it("materialization failure is its own phase with safe retry", () => {
    const state = reviewReducer(initialReviewState, {
      type: "START_SUCCEEDED",
      state: {
        status: "materialization_failed",
        session: { id: ids.session },
        progress: { total: 3, completed: 0, pending: 0, ready: 0, failed: 1, remaining: 3, current_position: null },
        current_activity: null,
      },
    });
    expect(state.phase).toBe("materializationFailed");
  });

  it("AMBIGUOUS attempt offers durable reconciliation", () => {
    let state = reviewReducer(initialReviewState, {
      type: "START_SUCCEEDED",
      state: activeSnapshot(mcqActivity()),
    });
    state = reviewReducer(state, { type: "ATTEMPT_AMBIGUOUS" });
    expect(state.phase).toBe("failure");
    expect(state.ambiguousAttemptActivityId).toBe(ids.sessionActivity);
    expect(state.error?.retryable).toBe(true);
  });

  it("assessment retry reuses the same attempt receipt", () => {
    let state = reviewReducer(initialReviewState, {
      type: "START_SUCCEEDED",
      state: activeSnapshot(mcqActivity()),
    });
    state = reviewReducer(state, { type: "ATTEMPT_SUCCEEDED", receipt: { attemptId: "att-9" } });
    state = reviewReducer(state, {
      type: "ASSESSMENT_FAILED",
      error: { scope: "assessment", message: "x", retryable: true },
    });
    expect(state.attempt?.attemptId).toBe("att-9");
    state = reviewReducer(state, {
      type: "ASSESSMENT_SUCCEEDED",
      feedback: { status: "assessed", outcome: "correct", correct: true, score: 1, feedbackText: null },
    });
    expect(state.phase).toBe("feedback");
    expect(state.attempt?.attemptId).toBe("att-9");
  });
});
