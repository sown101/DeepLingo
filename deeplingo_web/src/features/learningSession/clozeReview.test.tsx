import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ids } from "../../contracts/backendV1Fixtures";
import type { ApiClient } from "../../lib/api/apiClient";
import { parseActivityResult } from "../shared/activities/activityModels";
import { LearningSessionApi } from "./learningSessionApi";
import { parseVideoSessionNext } from "./learningSessionModels";
import { QuickReviewScreen } from "./QuickReviewScreen";

const groupId = "55555555-5555-5555-5555-555555555555";
const started = { session_id: ids.session, session_type: "practice", status: "active", activity_count: 1,
  created: true, next_session_activity_id: ids.sessionActivity };
const snapshot = { session_id: ids.session, status: "active", activity_count: 1, completed_count: 0,
  current_activity: { status: "ready", metadata: {}, activity: {
    session_activity_id: ids.sessionActivity, activity_type: "cloze", language_code: "zh", learning_object_id: null,
    execution: { cloze_text: "Gợi ý: Học tập\n\n我喜欢______中文。" },
  } },
};
function decoded(raw: unknown) {
  const state = parseVideoSessionNext(raw);
  return { state, activity: parseActivityResult(state.current_activity) };
}
function mount(api: object, path = `/review/quick?group_id=${groupId}&question_type=cloze`) {
  return render(<MemoryRouter initialEntries={[path]}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ContainerProvider container={{ learningSession: api,
        onboarding: { loadProfile: async () => ({ learning_language: "zh", support_language: "vi" }) },
        lists: { list: async () => [{ id: groupId, name: "Học tập" }] },
      } as unknown as AppContainer}><QuickReviewScreen /></ContainerProvider>
    </QueryClientProvider>
  </MemoryRouter>);
}

describe("Cloze review", () => {
  it("keeps the notebook and submits only text after Chinese composition ends", async () => {
    const submitAnswer = vi.fn(async () => ({ outcome: "incorrect", correct: false, score: 0, feedbackText: "Not quite." }));
    const api = { startQuickReview: vi.fn(async () => started),
      nextQuickReview: vi.fn(async () => decoded(snapshot)), attempts: { submitAnswer } };
    mount(api);
    const input = await screen.findByRole("textbox", { name: "Your answer for the blank" });
    expect(await screen.findByText("Chinese: type Chinese characters, not pinyin.")).toBeInTheDocument();
    expect(api.startQuickReview).toHaveBeenCalledWith(groupId, "cloze");
    expect(screen.getByRole("tab", { name: "Fill in the blank" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Notebook")).toHaveValue(groupId);
    expect(screen.getByRole("button", { name: "Check" })).toBeDisabled();

    await userEvent.type(input, " 学习 ");
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(submitAnswer).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: "Enter", isComposing: false });

    await waitFor(() => expect(submitAnswer).toHaveBeenCalledTimes(1));
    const call = submitAnswer.mock.calls[0] as unknown as unknown[];
    expect(call[1]).toEqual({ text: "学习" });
    expect(await screen.findByRole("heading", { name: "Not quite." })).toBeInTheDocument();
  });

  it("starts a new runner when the learner selects cloze", async () => {
    const choice = { ...snapshot, current_activity: { ...snapshot.current_activity, activity: {
      ...snapshot.current_activity.activity, activity_type: "mcq",
      execution: { question: "Choose a meaning", options: ["a", "b", "c", "Không nhớ"] },
    } } };
    const api = { startQuickReview: vi.fn(async () => started), nextQuickReview: vi.fn()
      .mockResolvedValueOnce(decoded(choice)).mockResolvedValueOnce(decoded(snapshot)), attempts: { submitAnswer: vi.fn() } };
    mount(api, `/review/quick?group_id=${groupId}`);
    expect(await screen.findByText("Choose a meaning")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Fill in the blank" }));
    expect(await screen.findByRole("textbox")).toBeInTheDocument();
    expect(api.startQuickReview).toHaveBeenLastCalledWith(groupId, "cloze");
    expect(screen.getByLabelText("Notebook")).toHaveValue(groupId);
  });

  it("sends the question selector on existing endpoints without question content", async () => {
    const client = { post: vi.fn(async () => started), get: vi.fn(async () => ({ language_code: "zh", due_count: 1, new_count: 0 })) };
    const api = new LearningSessionApi(client as unknown as ApiClient);
    await api.startQuickReview(groupId, "cloze");
    await api.previewQuickReview(groupId, "cloze");
    expect(client.post).toHaveBeenCalledWith(`/learner/me/quick-review/sessions?group_id=${groupId}&question_type=cloze`, {});
    expect(client.get).toHaveBeenCalledWith(`/learner/me/quick-review?group_id=${groupId}&question_type=cloze`);
  });
});
