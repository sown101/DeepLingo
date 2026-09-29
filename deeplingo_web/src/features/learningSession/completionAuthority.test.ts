import { describe, expect, it } from "vitest";
import { parseVideoSessionNext, parseVideoSessionStart } from "./learningSessionModels";
import { initialLearningSessionState, learningSessionReducer } from "./learningSessionReducer";

const empty = { session_id: "session-1", activity_count: 2, completed_count: 0, current_activity: null };

describe("W02 authoritative Practice terminal state", () => {
  it("planned/null never becomes completed even when accepted by the decoder", () => {
    const next = parseVideoSessionNext({ ...empty, status: "planned" });
    const state = learningSessionReducer({ ...initialLearningSessionState, sessionId: "session-1" }, { type: "NEXT_SUCCEEDED", next, activity: null });
    expect(state.phase).toBe("failure");
    expect(state.error?.scope).toBe("next");
    expect(state.error?.retryable).toBe(true);
  });

  it.each(["active", "planned"])("defensive reducer rejects absent execution for %s without completion", (status) => {
    const state = learningSessionReducer({ ...initialLearningSessionState, sessionId: "session-1" }, {type: "NEXT_SUCCEEDED", next: {...empty, status}, activity: null});
    expect(state.phase).toBe("failure");
    expect(state.sessionId).toBe("session-1");
    expect(state.completedCount).toBe(0);
  });

  it("active/null is inconsistent transport, not a terminal response", () => {
    expect(() => parseVideoSessionNext({ ...empty, status: "active" })).toThrow("Inconsistent");
  });

  it("explicit complete is terminal, but inconsistent complete counts fail closed", () => {
    const next = parseVideoSessionNext({ ...empty, status: "completed", completed_count: 2 });
    expect(learningSessionReducer(initialLearningSessionState, {type:"NEXT_SUCCEEDED", next, activity:null}).phase).toBe("completed");
    expect(() => parseVideoSessionNext({...empty,status:"completed"})).toThrow();
  });

  it("missing start next ID does not infer completion and still requires /next", () => {
    const start = parseVideoSessionStart({session_id:"session-1", session_type:"practice",status:"planned",created:false,activity_count:2});
    expect(start.next_session_activity_id).toBeNull();
    const state = learningSessionReducer(initialLearningSessionState,{type:"START_SUCCEEDED",sessionId:start.session_id,activityCount:start.activity_count});
    expect(state.phase).toBe("loadingActivity");
  });

  it("materialization failure/transient next error and retry remain nonterminal", () => {
    let state = learningSessionReducer({...initialLearningSessionState, sessionId:"session-1"},{type:"NEXT_SUCCEEDED",next:{...empty,status:"materialization_failed"},activity:null});
    expect(state.phase).toBe("failure");
    expect(state.error?.scope).toBe("materialization");
    state = learningSessionReducer(state,{type:"NEXT_FAILED",error:{scope:"next",message:"timeout",retryable:true}});
    state = learningSessionReducer(state,{type:"CONTINUE"});
    expect(state.phase).toBe("loadingNext");
    expect(state.sessionId).toBe("session-1");
    expect(state.activity).toBeNull();
    expect(state.completedCount).toBe(0);
  });
});
