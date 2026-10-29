import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { ids } from "../../contracts/backendV1Fixtures";
import { parseActivityResult } from "../shared/activities/activityModels";
import { QuickReviewScreen } from "./QuickReviewScreen";
import { QuickReviewCard } from "./QuickReviewCard";
import {
  parseQuickReviewPreview,
  parseVideoSessionNext,
  parseVideoSessionStart,
  QUICK_REVIEW_MAX_ACTIVITIES,
} from "./learningSessionModels";
import { LearningSessionApi } from "./learningSessionApi";
import type { ApiClient } from "../../lib/api/apiClient";

// M1 S5: Quick review runs its own screen over the shared server-graded session runner; the client only answers.
const raw = { session_id: ids.session, activity_count: 1, completed_count: 0, current_activity: null };
const mcq = {
  ...raw, status: "active",
  current_activity: { status: "ready", reason: null, metadata: {}, activity: {
    session_activity_id: ids.sessionActivity, activity_type: "mcq" as const, learning_object_id: null,
    language_code: "en",
    execution: { question: "In this sentence, what does “put off” mean?\n\nWe put off the trip.",
                 options: ["To delay.", "To stop trying.", "To run.", "Không nhớ"] } } },
};
const decoded = (snapshot: unknown) => {
  const state = parseVideoSessionNext(snapshot);
  return { state, activity: parseActivityResult(state.current_activity) };
};

function mountSession(api: object, path = "/review/quick") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/review/quick" element={
          <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
            <ContainerProvider container={{ learningSession: api,
              onboarding: { loadProfile: async () => ({ learning_language: "en", support_language: "vi" }) },
              lists: { list: async () => [] },
            } as unknown as AppContainer}>
              <QuickReviewScreen />
            </ContainerProvider>
          </QueryClientProvider>
        } />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Quick review (M1 S5)", () => {
  it("keeps the notebook selector when starting and offers a path back to it", async () => {
    const groupId = "55555555-5555-5555-5555-555555555555";
    const api = {
      startQuickReview: vi.fn(async () => ({ session_id: ids.session, status: "active", activity_count: 1,
                                            created: true, next_session_activity_id: ids.sessionActivity })),
      nextQuickReview: vi.fn(async () => decoded(mcq)),
      attempts: { submitAnswer: vi.fn() },
    };
    mountSession(api, `/review/quick?group_id=${groupId}`);
    expect(await screen.findByText(/In this sentence/)).toBeInTheDocument();
    expect(api.startQuickReview).toHaveBeenCalledWith(groupId);
    expect(screen.getByRole("link", { name: "Back to notebook" })).toHaveAttribute("href", `/words/lists/${groupId}`);
  });
  it("starts the server batch, sends only the chosen option and ends when no next batch remains", async () => {
    const api = {
      startQuickReview: startOnce(),
      startOrResume: vi.fn(),
      next: vi.fn(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(mcq))
        .mockResolvedValueOnce(decoded({ ...raw, status: "completed", completed_count: 1 })),
      attempts: {
        submitAnswer: vi.fn(async () => ({ outcome: "incorrect", correct: false, score: 0, feedbackText: "Not quite." })),
      },
    };
    mountSession(api);
    expect(await screen.findByRole("heading", { name: "Quick review" })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("radio", { name: "Không nhớ" }).catch(() =>
      screen.getByRole("button", { name: "Không nhớ" })));
    const check = screen.queryByRole("button", { name: "Check" });
    if (check) await userEvent.click(check);
    await userEvent.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Quick review done")).toBeInTheDocument();
    expect(api.startQuickReview).toHaveBeenCalledTimes(2);
    expect(api.startOrResume).not.toHaveBeenCalled();
    // Quick review's own next serves stored questions; the practice next (which may generate) is never used.
    expect(api.nextQuickReview).toHaveBeenCalledWith(ids.session);
    expect(api.next).not.toHaveBeenCalled();
    // Only the chosen option index is sent ("Không nhớ" is option 3); the server grades it.
    const call = api.attempts.submitAnswer.mock.calls[0] as unknown as unknown[];
    expect(call[1]).toEqual({ selected_option: 3 });
    expect(JSON.stringify(call)).not.toMatch(/correct|score|rating|due/);
  });

  it("explains an empty batch instead of failing silently", async () => {
    const api = {
      startQuickReview: vi.fn(async () => {
        throw new ApiError("conflict", 409, { code: "quick_review_empty", message: "Nothing to review right now." });
      }),
      nextQuickReview: vi.fn(),
      attempts: { submitAnswer: vi.fn() },
    };
    mountSession(api);
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing to review right now");
    expect(api.nextQuickReview).not.toHaveBeenCalled();
  });

  it("the Home card shows server counts and offers Start only when there is something to review", async () => {
    const render_ = (preview: unknown) => {
      const api = { previewQuickReview: vi.fn(async () => parseQuickReviewPreview(preview)) };
      return render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <ContainerProvider container={{ learningSession: api } as unknown as AppContainer}>
            <MemoryRouter><QuickReviewCard /></MemoryRouter>
          </ContainerProvider>
        </QueryClientProvider>,
      );
    };
    const view = render_({ language_code: "en", due_count: 3, new_count: 2 });
    expect(await screen.findByText("3 due · 2 new")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start" })).toHaveAttribute("href", "/review/quick");
    view.unmount();
    render_({ language_code: "en", due_count: 0, new_count: 0 });
    expect(await screen.findByText(/Nothing to review right now/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Start" })).toBeNull();
  });

  it("rejects malformed preview counts", () => {
    for (const bad of [{ language_code: "en", due_count: -1, new_count: 0 }, { due_count: 1, new_count: 0 },
                       { language_code: "en", due_count: "3", new_count: 0 }]) {
      expect(() => parseQuickReviewPreview(bad)).toThrow(ApiError);
    }
  });
});

function startOnce() {
  // One available batch, then the server reports exhaustion when the client asks for another.
  return vi.fn().mockResolvedValueOnce({ session_id: ids.session, session_type: "practice", status: "active",
    activity_count: 1, created: true, next_session_activity_id: ids.sessionActivity })
    .mockRejectedValue(new ApiError("conflict", 409, { code: "quick_review_empty" }));
}

describe("Quick review completion (M1 S7d)", () => {
  const ITEM = "dddddddd-2222-3333-4444-555555555555";
  const withContext = (context: unknown) => ({
    ...mcq,
    current_activity: { ...mcq.current_activity, activity: { ...mcq.current_activity.activity,
      execution: { ...mcq.current_activity.activity.execution, context } } },
  });

  it("“Bỏ mục này” sends only selectors, is not an answer, and moves on", async () => {
    const api = {
      startQuickReview: startOnce(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(mcq))
        .mockResolvedValueOnce(decoded({ ...raw, status: "completed", completed_count: 1 })),
      skipQuickReviewItem: vi.fn(async () => ({ conceptId: "c", questionClosed: true })),
      attempts: { submitAnswer: vi.fn() },
    };
    mountSession(api);
    await userEvent.click(await screen.findByRole("button", { name: "Bỏ mục này" }));
    expect(await screen.findByText("Quick review done")).toBeInTheDocument();
    expect(api.skipQuickReviewItem).toHaveBeenCalledWith(ids.session, ids.sessionActivity);
    expect(api.attempts.submitAnswer).not.toHaveBeenCalled();
  });

  it("an answer to a question closed by a skip elsewhere moves on with no error (A25)", async () => {
    const api = {
      startQuickReview: startOnce(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(mcq))
        .mockResolvedValueOnce(decoded({ ...raw, status: "completed", completed_count: 1 })),
      attempts: {
        submitAnswer: vi.fn(async () => { throw new ApiError("conflict", 409, { message: "activity_closed" }); }),
      },
    };
    mountSession(api);
    await userEvent.click(await screen.findByRole("radio", { name: "Không nhớ" }).catch(() =>
      screen.getByRole("button", { name: "Không nhớ" })));
    const check = screen.queryByRole("button", { name: "Check" });
    if (check) await userEvent.click(check);
    expect(await screen.findByText("Quick review done")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.nextQuickReview).toHaveBeenCalledTimes(2);
  });

  it("an answer to a question that is already answered elsewhere moves on with no error (B4.2)", async () => {
    const api = {
      startQuickReview: startOnce(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(mcq))
        .mockResolvedValueOnce(decoded({ ...raw, status: "completed", completed_count: 1 })),
      attempts: {
        submitAnswer: vi.fn(async () => { throw new ApiError("conflict", 409, { message: "activity_answered" }); }),
      },
    };
    mountSession(api);
    await userEvent.click(await screen.findByRole("radio", { name: "Không nhớ" }).catch(() =>
      screen.getByRole("button", { name: "Không nhớ" })));
    const check = screen.queryByRole("button", { name: "Check" });
    if (check) await userEvent.click(check);
    expect(await screen.findByText("Quick review done")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.attempts.submitAnswer).toHaveBeenCalledTimes(1);
  });

  it("a pending answer to a question closed meanwhile is settled on start and the batch goes on (A25)", async () => {
    const api = {
      startQuickReview: startOnce(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(mcq)),
      attempts: {
        recoverPending: vi.fn(async () => { throw new ApiError("conflict", 409, { message: "activity_closed" }); }),
        submitAnswer: vi.fn(),
      },
    };
    mountSession(api);
    expect(await screen.findByRole("button", { name: "Bỏ mục này" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.attempts.recoverPending).toHaveBeenCalledTimes(1);
    expect(api.nextQuickReview).toHaveBeenCalledTimes(1);
  });

  it("“Xem ngữ cảnh” opens the learner's video at that sentence; an example names its source", async () => {
    const api = {
      startQuickReview: startOnce(),
      nextQuickReview: vi.fn().mockResolvedValueOnce(decoded(withContext({ kind: "video", library_item_id: ITEM, start_ms: 42000 }))),
      attempts: { submitAnswer: vi.fn() },
    };
    mountSession(api);
    expect(await screen.findByRole("link", { name: "Xem ngữ cảnh" }))
      .toHaveAttribute("href", `/library/videos/${ITEM}/watch?at=42000`);
  });

  it("a malformed context only hides the link", () => {
    const parsed = decoded(withContext({ kind: "video", library_item_id: "not-an-id", start_ms: -1 }));
    expect(parsed.activity?.payload.kind === "mcq" && parsed.activity.payload.execution.context).toBeNull();
    const example = decoded(withContext({ kind: "example", source_kind: "dictionary" }));
    expect(example.activity?.payload.kind === "mcq" && example.activity.payload.execution.context)
      .toEqual({ kind: "example", source_kind: "dictionary" });
  });
});

describe("Quick review batch size", () => {
  const start = (count: number) => ({ session_id: ids.session, session_type: "practice", status: "active",
                                      created: true, activity_count: count, next_session_activity_id: ids.sessionActivity });
  const next = (count: number) => ({ ...mcq, activity_count: count, completed_count: 0 });

  it("accepts a server batch of up to 20 questions; practice keeps its 3-question bound", () => {
    expect(parseVideoSessionStart(start(10), QUICK_REVIEW_MAX_ACTIVITIES).activity_count).toBe(10);
    expect(parseVideoSessionNext(next(20), QUICK_REVIEW_MAX_ACTIVITIES).activity_count).toBe(20);
    expect(() => parseVideoSessionStart(start(21), QUICK_REVIEW_MAX_ACTIVITIES)).toThrow(ApiError);
    expect(() => parseVideoSessionStart(start(4))).toThrow(ApiError);
    expect(() => parseVideoSessionNext(next(4))).toThrow(ApiError);
  });

  it("the Quick review API decodes a default 10-question batch end to end", async () => {
    const client = {
      post: vi.fn(async () => start(10)),
      get: vi.fn(async () => next(10)),
    } as unknown as ApiClient;
    const api = new LearningSessionApi(client);
    const started = await api.startQuickReview();
    expect(started.activity_count).toBe(10);
    const served = await api.nextQuickReview(started.session_id);
    expect(served.state.activity_count).toBe(10);
    expect(served.activity?.payload.kind).toBe("mcq");
  });

  it("sends only a notebook selector on the existing start and preview routes", async () => {
    const groupId = "55555555-5555-5555-5555-555555555555";
    const client = {
      post: vi.fn(async () => start(10)),
      get: vi.fn(async () => ({ language_code: "en", due_count: 1, new_count: 2 })),
    };
    const api = new LearningSessionApi(client as unknown as ApiClient);
    await api.startQuickReview(groupId);
    await api.previewQuickReview(groupId);
    expect(client.post).toHaveBeenCalledWith(`/learner/me/quick-review/sessions?group_id=${groupId}`, {});
    expect(client.get).toHaveBeenCalledWith(`/learner/me/quick-review?group_id=${groupId}`);
  });
});
