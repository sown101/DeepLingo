import { describe, expect, it } from "vitest";
import {
  initialLearningSessionState,
  learningSessionReducer,
  canRetryAssessment,
} from "./learningSessionReducer";
import type { ParsedActivity } from "../shared/activities/activityModels";
import type { VideoLearningSessionNext } from "../../lib/api/dto";

function clozeActivity(activityId = "activity-1"): ParsedActivity {
  return {
    sessionActivityId: activityId,
    activityType: "cloze",
    languageCode: "en",
    learningObjectId: null,
    payload: { kind: "cloze", execution: { cloze_text: "I ______ yesterday." } },
  };
}

function activeNext(activity: ParsedActivity | null, completed = 0): VideoLearningSessionNext {
  return {
    session_id: "session-1",
    status: "active",
    activity_count: 2,
    completed_count: completed,
    current_activity: activity
      ? {
          status: "ready",
          activity: {
            session_activity_id: activity.sessionActivityId,
            activity_type: activity.activityType as never,
            learning_object_id: activity.learningObjectId,
            language_code: activity.languageCode,
            execution: { cloze_text: "I ______ yesterday." },
          },
          reason: null,
          metadata: {},
        }
      : null,
  };
}

function startedState(): ReturnType<typeof learningSessionReducer> {
  let state = learningSessionReducer(initialLearningSessionState, {
    type: "START_SUCCEEDED",
    sessionId: "session-1",
    activityCount: 2,
  });
  state = learningSessionReducer(state, {
    type: "NEXT_SUCCEEDED",
    next: activeNext(clozeActivity()),
    activity: clozeActivity(),
  });
  return state;
}

describe("Learning Session state machine", () => {
  it("moves start -> loadingActivity -> ready", () => {
    const state = startedState();
    expect(state.phase).toBe("ready");
    expect(state.activity?.payload.kind).toBe("cloze");
  });

  it("server completion reports completed; client never computes its own index", () => {
    let state = startedState();
    state = learningSessionReducer(state, { type: "CONTINUE" });
    expect(state.phase).toBe("loadingNext");
    state = learningSessionReducer(state, {
      type: "NEXT_SUCCEEDED",
      next: { session_id: "session-1", status: "completed", activity_count: 2, completed_count: 2, current_activity: null },
      activity: null,
    });
    expect(state.phase).toBe("completed");
  });

  it("materialization failure is retryable and does not swap activity types", () => {
    const state = learningSessionReducer(startedState(), {
      type: "NEXT_SUCCEEDED",
      next: { session_id: "session-1", status: "materialization_failed", activity_count: 2, completed_count: 0, current_activity: null },
      activity: null,
    });
    expect(state.phase).toBe("failure");
    expect(state.error?.scope).toBe("materialization");
    expect(state.error?.retryable).toBe(true);
  });

  it("unsupported activity cannot submit and is not retryable client-side", () => {
    const unknown: ParsedActivity = {
      sessionActivityId: "a2",
      activityType: "unknown",
      languageCode: "en",
      learningObjectId: null,
      payload: { kind: "unknown" },
    };
    const state = learningSessionReducer(startedState(), {
      type: "NEXT_SUCCEEDED",
      next: activeNext(unknown),
      activity: unknown,
    });
    expect(state.phase).toBe("failure");
    expect(state.error?.scope).toBe("unsupported");
    expect(state.error?.retryable).toBe(false);
  });

  it("attempt success leads to assessing then feedback", () => {
    let state = startedState();
    state = learningSessionReducer(state, {
      type: "ATTEMPT_SUCCEEDED",
      receipt: { attemptId: "attempt-1" },
    });
    expect(state.phase).toBe("assessing");
    expect(state.attempt?.attemptId).toBe("attempt-1");
    state = learningSessionReducer(state, {
      type: "ASSESSMENT_SUCCEEDED",
      feedback: { status: "assessed", outcome: "correct", correct: true, score: 1, feedbackText: "Correct." },
    });
    expect(state.phase).toBe("feedback");
  });

  it("AMBIGUOUS attempt offers original durable reconciliation", () => {
    let state = startedState();
    state = learningSessionReducer(state, { type: "ATTEMPT_AMBIGUOUS" });
    expect(state.phase).toBe("failure");
    expect(state.ambiguousAttemptActivityId).toBe("activity-1");
    expect(state.error?.retryable).toBe(true);
    expect(state.error?.message).toMatch(/saved|reconcile|original/i);
  });

  it("assessment failure keeps the SAME attempt for retry (no second Attempt)", () => {
    let state = startedState();
    state = learningSessionReducer(state, {
      type: "ATTEMPT_SUCCEEDED",
      receipt: { attemptId: "attempt-1" },
    });
    state = learningSessionReducer(state, {
      type: "ASSESSMENT_FAILED",
      error: { scope: "assessment", message: "failed", retryable: true },
    });
    expect(state.phase).toBe("failure");
    expect(state.attempt?.attemptId).toBe("attempt-1");
    expect(canRetryAssessment(state)).toBe(true);
    // retrying assessment keeps the attempt id
    state = learningSessionReducer(state, {
      type: "ASSESSMENT_SUCCEEDED",
      feedback: { status: "assessed", outcome: "incorrect", correct: false, score: 0, feedbackText: "Not quite." },
    });
    expect(state.attempt?.attemptId).toBe("attempt-1");
    expect(state.phase).toBe("feedback");
  });

  it("CONTINUE clears feedback and attempt before next load", () => {
    let state = startedState();
    state = learningSessionReducer(state, {
      type: "ATTEMPT_SUCCEEDED",
      receipt: { attemptId: "attempt-1" },
    });
    state = learningSessionReducer(state, {
      type: "ASSESSMENT_SUCCEEDED",
      feedback: { status: "assessed", outcome: "correct", correct: true, score: 1, feedbackText: null },
    });
    state = learningSessionReducer(state, { type: "CONTINUE" });
    expect(state.feedback).toBeNull();
    expect(state.attempt).toBeNull();
    expect(state.phase).toBe("loadingNext");
  });

  it("START bumps the generation so stale responses are ignored", () => {
    let state = startedState();
    const generation = state.startGeneration;
    state = learningSessionReducer(state, { type: "START" });
    expect(state.startGeneration).toBe(generation + 1);
    expect(state.phase).toBe("starting");
  });
});
