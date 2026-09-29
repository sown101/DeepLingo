import { describe, expect, it } from "vitest";
import { parseVideoSessionNext, parseVideoSessionStart } from "./learningSessionModels";
import { initialLearningSessionState, learningSessionReducer } from "./learningSessionReducer";
import { ids } from "../../contracts/backendV1Fixtures";

const empty = { session_id: ids.session, activity_count: 2, completed_count: 0, current_activity: null };

describe("W02 authoritative Practice terminal state", () => {
  it("planned is not emitted by current Practice /next and cannot become completion", () => {
    expect(() => parseVideoSessionNext({ ...empty, status: "planned" })).toThrow();
  });

  it.each(["active", "planned"])("defensive reducer rejects absent execution for %s without completion", (status) => {
    const state = learningSessionReducer({ ...initialLearningSessionState, sessionId: "session-1" }, {type: "NEXT_SUCCEEDED", next: {...empty, status}, activity: null});
    expect(state.phase).toBe("failure");
    expect(state.sessionId).toBe("session-1");
    expect(state.completedCount).toBe(0);
  });

  it("active/null is inconsistent transport, not a terminal response", () => {
    expect(() => parseVideoSessionNext({ ...empty, status: "active" })).toThrow();
  });

  it("explicit complete is terminal, but inconsistent complete counts fail closed", () => {
    const next = parseVideoSessionNext({ ...empty, status: "completed", completed_count: 2 });
    expect(learningSessionReducer(initialLearningSessionState, {type:"NEXT_SUCCEEDED", next, activity:null}).phase).toBe("completed");
    expect(() => parseVideoSessionNext({...empty,status:"completed"})).toThrow();
  });

  it("omitted start next ID is rejected rather than treated as a valid planned snapshot", () => {
    expect(() => parseVideoSessionStart({session_id:ids.session, session_type:"practice",status:"planned",created:false,activity_count:2})).toThrow();
  });

  it("materialization failure/transient next error and retry remain nonterminal", () => {
    let state = learningSessionReducer({...initialLearningSessionState, sessionId:ids.session},{type:"NEXT_SUCCEEDED",next:{...empty,status:"materialization_failed"},activity:null});
    expect(state.phase).toBe("failure");
    expect(state.error?.scope).toBe("materialization");
    state = learningSessionReducer(state,{type:"NEXT_FAILED",error:{scope:"next",message:"timeout",retryable:true}});
    state = learningSessionReducer(state,{type:"CONTINUE"});
    expect(state.phase).toBe("loadingNext");
    expect(state.sessionId).toBe(ids.session);
    expect(state.activity).toBeNull();
    expect(state.completedCount).toBe(0);
  });
});
