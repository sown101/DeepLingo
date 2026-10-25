import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { LearningSessionScreen } from "./LearningSessionScreen";
import { parseVideoSessionNext } from "./learningSessionModels";
import type { AssessmentFeedback } from "../shared/activities/activityModels";
import { parseActivityResult } from "../shared/activities/activityModels";
import { ApiError } from "../../lib/api/errors";
import { ids } from "../../contracts/backendV1Fixtures";

const raw = {session_id:ids.session,activity_count:2,completed_count:0,current_activity:null};
const active = { ...raw, status:"active", current_activity:{ status:"ready", reason:null,metadata:{},activity:{session_activity_id:ids.sessionActivity,activity_type:"cloze" as const, learning_object_id:null,language_code:"en",execution:{cloze_text:"I ______ yesterday."}}}};
const decoded = (snapshot: unknown) => {
  const state = parseVideoSessionNext(snapshot);
  return { state, activity: parseActivityResult(state.current_activity) };
};
function setup() {
  const api = {
    startExamplePractice:vi.fn(async () => ({session_id:ids.session,session_type:"practice",status:"planned",activity_count:2,created:false,next_session_activity_id:ids.sessionActivity})),
    next:vi.fn(),
    attempts:{submitAttempt:vi.fn(async () => ({attemptId:"server-receipt"})),assessAttempt:vi.fn(async (): Promise<AssessmentFeedback> => ({status:"unassessed",outcome:"uncertain",score:null,correct:null,feedbackText:null}))},
  };
  return {api, mount:() => render(<MemoryRouter initialEntries={["/words/c1/practice"]}><Routes><Route path="/words/:conceptId/practice" element={
    <ContainerProvider container={{learningSession:api} as unknown as AppContainer}><LearningSessionScreen examplePractice /></ContainerProvider>
  } /></Routes></MemoryRouter>)};
}

describe("W02 mounted Practice progression", () => {
  it("materialization failure -> Retry /next -> executable activity; does not restart or invent progress", async () => {
    const {api,mount} = setup();
    api.next.mockResolvedValueOnce(decoded({...raw,status:"materialization_failed"})).mockResolvedValueOnce(decoded(active));
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be prepared");
    expect(screen.getByText("0 of 2")).toHaveClass("session-progress-count");
    expect(screen.queryByText(/Activity \d+ of \d+/)).not.toBeInTheDocument();
    expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button",{name:"Retry"}));
    await screen.findByLabelText("Your answer for the blank");
    expect(screen.getByText("Practice progress")).toBeVisible();
    expect(screen.getByText("0 of 2")).toHaveClass("session-progress-count");
    expect(api.startExamplePractice).toHaveBeenCalledTimes(1);
    expect(api.next.mock.calls).toEqual([[ids.session],[ids.session]]);
    expect(screen.getByText("0 of 2")).toBeInTheDocument();
    expect(api.attempts.submitAttempt).not.toHaveBeenCalled();
  });

  it("materialization/transient failure/loading are distinct from explicit server completion", async () => {
    const {api,mount} = setup();
    let resolve!: (result: ReturnType<typeof decoded>) => void;
    api.next.mockResolvedValueOnce(decoded({...raw,status:"materialization_failed"}))
      .mockRejectedValueOnce(new ApiError("timeout",null,{message:"synthetic timeout"}))
      .mockImplementationOnce(() => new Promise((yes) => {resolve=yes;}));
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be prepared");
    await userEvent.click(screen.getByRole("button",{name:"Retry"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("timed out");
    await userEvent.click(screen.getByRole("button",{name:"Retry"}));
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(screen.getByText("Practice progress")).toBeVisible();
    expect(screen.getByText("0 of 2")).toHaveClass("session-progress-count");
    expect(screen.queryByText("Practice complete")).not.toBeInTheDocument();
    resolve(decoded({...raw,status:"completed",completed_count:2}));
    await screen.findByText("Practice complete");
    expect(screen.getByText("2 of 2")).toHaveClass("session-progress-count");
    expect(api.startExamplePractice).toHaveBeenCalledTimes(1);
    expect(api.attempts.submitAttempt).not.toHaveBeenCalled();
  });

  it.each(["assessed","unassessed"] as const)("feedback (%s) never locally increments completed_count; only /next advances", async (status) => {
    const {api,mount} = setup();
    api.next.mockResolvedValueOnce(decoded(active)).mockResolvedValueOnce(decoded({...raw,status:"completed",completed_count:2}));
    api.attempts.assessAttempt.mockResolvedValueOnce({status,outcome:status==="assessed"?"correct":"uncertain",correct:status==="assessed"?true:null,score:status==="assessed"?1:null,feedbackText:null});
    mount();
    await userEvent.type(await screen.findByLabelText("Your answer for the blank"),"walked");
    await userEvent.click(screen.getByRole("button",{name:"Check"}));
    await screen.findByRole("button",{name:"Continue"});
    expect(screen.getByText("Practice progress")).toBeVisible();
    expect(screen.getByText("0 of 2")).toBeInTheDocument();
    expect(api.attempts.submitAttempt).toHaveBeenCalledWith(ids.sessionActivity,{text:"walked"});
    expect(api.attempts.assessAttempt).toHaveBeenCalledWith("server-receipt");
    await userEvent.click(screen.getByRole("button",{name:"Continue"}));
    await screen.findByText("Practice complete");
    await waitFor(() => expect(api.next).toHaveBeenCalledTimes(2));
    expect(api.attempts.submitAttempt).toHaveBeenCalledTimes(1);
  });
});
