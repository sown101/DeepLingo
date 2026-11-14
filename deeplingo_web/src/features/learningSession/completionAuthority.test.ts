import { describe, expect, it } from "vitest";
import { parseVideoSessionNext, parseVideoSessionStart } from "./learningSessionModels";
import { ids } from "../../contracts/backendV1Fixtures";

// The session models still parse the stored-session responses the video screens and the Flutter contract share.
const empty = { session_id: ids.session, activity_count: 2, completed_count: 0, current_activity: null };

describe("W02 authoritative Practice terminal state", () => {
  it("planned is not emitted by current Practice /next and cannot become completion", () => {
    expect(() => parseVideoSessionNext({ ...empty, status: "planned" })).toThrow();
  });

  it("active/null is inconsistent transport, not a terminal response", () => {
    expect(() => parseVideoSessionNext({ ...empty, status: "active" })).toThrow();
  });

  it("explicit complete is terminal, but inconsistent complete counts fail closed", () => {
    expect(parseVideoSessionNext({ ...empty, status: "completed", completed_count: 2 }).status).toBe("completed");
    expect(() => parseVideoSessionNext({...empty,status:"completed"})).toThrow();
  });

  it("omitted start next ID is rejected rather than treated as a valid planned snapshot", () => {
    expect(() => parseVideoSessionStart({session_id:ids.session, session_type:"practice",status:"planned",created:false,activity_count:2})).toThrow();
  });
});