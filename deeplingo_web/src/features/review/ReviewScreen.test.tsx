import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { reviewQueue, reviewSessions } from "../../contracts/backendV1Fixtures";
import type { ReviewQueuePreview, ReviewSessionState } from "../../lib/api/dto";
import { ReviewScreen } from "./ReviewScreen";

function makeReview() {
  return {
    previewQueue: vi.fn(async (): Promise<ReviewQueuePreview> => reviewQueue),
    startOrResume: vi.fn(async (): Promise<ReviewSessionState> => reviewSessions.active as ReviewSessionState),
    nextActivity: vi.fn(async (): Promise<ReviewSessionState> => reviewSessions.active as ReviewSessionState),
    loadForecast: vi.fn(async () => ({
      due_now: 2,
      days: [
        { date: "2026-10-14", due: 2 },
        { date: "2026-10-15", due: 1 },
      ],
      due_now_by_mode: [{ review_mode: "concept_to_meaning" as const, due: 2 }],
    })),
    attempts: {
      recoverPending: vi.fn(async () => null),
      submitAttempt: vi.fn(),
      assessAttempt: vi.fn(),
    },
  };
}

function mount(review: ReturnType<typeof makeReview>) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/review"]}>
        <ContainerProvider container={{ review } as unknown as AppContainer}>
          <ReviewScreen />
        </ContainerProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Review presentation state boundaries", () => {
  it("shows queue loading, then the available/start card without a second loading state", async () => {
    const review = makeReview();
    let resolveQueue!: (value: typeof reviewQueue) => void;
    review.previewQueue.mockImplementation(() => new Promise((resolve) => { resolveQueue = resolve; }));
    mount(review);

    expect(screen.getByRole("status")).toHaveTextContent("Checking review availability");
    expect(screen.queryByRole("heading", { name: "Review is available" })).not.toBeInTheDocument();

    await waitFor(() => expect(review.previewQueue).toHaveBeenCalledOnce());
    // A preview of one item could never count more than one (capped by max_items).
    expect(review.previewQueue).toHaveBeenCalledWith(20);
    await act(async () => resolveQueue(reviewQueue));
    expect(await screen.findByRole("heading", { name: "Review is available" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Start review" })).toBeVisible();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("replaces the available card with one start status while starting", async () => {
    const review = makeReview();
    let resolveStart!: (value: ReviewSessionState) => void;
    review.startOrResume.mockImplementation(() => new Promise((resolve) => { resolveStart = resolve; }));
    mount(review);
    await screen.findByRole("button", { name: "Start review" });

    await userEvent.click(screen.getByRole("button", { name: "Start review" }));
    expect(screen.getByRole("status")).toHaveTextContent("Starting review");
    expect(screen.queryByRole("heading", { name: "Review is available" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start review" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Starting review" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Starting…" })).toBeDisabled();
    expect(screen.getAllByRole("status")).toHaveLength(1);

    await act(async () => resolveStart(reviewSessions.active as ReviewSessionState));
    expect(await screen.findByText("Choose one")).toBeVisible();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("keeps the active server activity presentation intact", async () => {
    const review = makeReview();
    mount(review);
    await userEvent.click(await screen.findByRole("button", { name: "Start review" }));
    expect(await screen.findByText("Choose one")).toBeVisible();
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    expect(screen.queryByRole("heading", { name: "Review is available" })).not.toBeInTheDocument();
  });

  it("keeps materialization failure retryable and does not display completion", async () => {
    const review = makeReview();
    review.startOrResume.mockResolvedValue(reviewSessions.materializationFailed as ReviewSessionState);
    review.nextActivity.mockResolvedValue(reviewSessions.materializationFailed as ReviewSessionState);
    mount(review);
    await userEvent.click(await screen.findByRole("button", { name: "Start review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("could not be prepared");
    expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
    expect(screen.queryByText("Review complete")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be prepared");
    expect(review.nextActivity).toHaveBeenCalledTimes(1);
  });

  it("shows completed and nothing-due only for their explicit server states", async () => {
    const completed = makeReview();
    completed.startOrResume.mockResolvedValue(reviewSessions.completed as ReviewSessionState);
    const { unmount } = mount(completed);
    await userEvent.click(await screen.findByRole("button", { name: "Start review" }));
    expect(await screen.findByRole("heading", { name: "Review complete" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Start review" })).not.toBeInTheDocument();
    unmount();

    const nothingDue = makeReview();
    nothingDue.previewQueue.mockResolvedValue({ available_count: 0, due_count: 0, overdue_count: 0, new_count: 0 });
    mount(nothingDue);
    expect(await screen.findByRole("heading", { name: "No review is due" })).toBeVisible();
    expect(nothingDue.startOrResume).not.toHaveBeenCalled();
  });
});

describe("Review forecast panel", () => {
  it("shows the server forecast and due-now counts beside the start card", async () => {
    const review = makeReview();
    mount(review);

    expect(await screen.findByRole("heading", { name: "Coming up this week" })).toBeVisible();
    expect(screen.getByLabelText("Today: 2 due")).toBeInTheDocument();
    expect(screen.getByText("Meaning")).toBeVisible();
    expect(review.loadForecast).toHaveBeenCalledWith(7);
  });

  it("keeps the review flow usable when the forecast fails", async () => {
    const review = makeReview();
    review.loadForecast.mockRejectedValue(new Error("offline"));
    mount(review);

    expect(await screen.findByRole("heading", { name: "Review is available" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Coming up this week" })).not.toBeInTheDocument();
  });
});
