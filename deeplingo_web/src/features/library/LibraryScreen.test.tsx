import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LibraryScreen } from "./LibraryScreen";
import type { LibraryApi } from "./libraryApi";
import { ProgressScreen } from "../progress/ProgressScreen";
import type { ProgressApi } from "../progress/progressApi";
import type { LibraryVideoDetail, LearnerSkillState, LearnerVideoImportResponse } from "../../lib/api/dto";
import { ContainerProvider } from "../../app/container";
import type { AppContainer } from "../../app/container";

function renderWithProviders(ui: React.ReactElement, container: Partial<AppContainer>) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ContainerProvider container={container as AppContainer}>{ui}</ContainerProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const readyItem: LibraryVideoDetail = {
  library_item_id: "11111111-1111-1111-1111-111111111111",
  video_id: "22222222-2222-2222-2222-222222222222",
  title: "Me at the zoo",
  thumbnail_url: null,
  duration_ms: 19000,
  source: "youtube",
  processing_status: "ready",
  learning_status: "ready",
  learning_object_count: 10,
  learning_prepared_language_code: "vi",
  language_code: "en",
  added_at: "2026-09-24T10:00:00Z",
  failure: null,
  description: null,
  transcript_available: true,
};

function fakeLibraryApi(overrides: Partial<LibraryApi> = {}): LibraryApi {
  const api = {
    listVideos: vi.fn().mockResolvedValue([readyItem]),
    getVideo: vi.fn(),
    importVideo: vi.fn().mockResolvedValue({ command_status: "accepted", item: readyItem } satisfies LearnerVideoImportResponse),
    retryVideo: vi.fn().mockResolvedValue({ command_status: "retry_accepted", item: readyItem }),
    retryLearning: vi.fn(),
  };
  return Object.assign(api, overrides) as unknown as LibraryApi;
}

describe("Library", () => {
  it("shows ready items with an Open link", async () => {
    renderWithProviders(<LibraryScreen />, { library: fakeLibraryApi() });
    expect(await screen.findByText("Me at the zoo")).toBeInTheDocument();
    expect(screen.getByText("Ready for practice")).toBeInTheDocument();
    // Card titles are h2: valid h1 (page) -> h2 (card) heading order.
    expect(screen.getByRole("heading", { name: "Me at the zoo", level: 2 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      "/library/videos/11111111-1111-1111-1111-111111111111",
    );
  });

  it("import submits only the learner-pasted URL", async () => {
    const library = fakeLibraryApi();
    renderWithProviders(<LibraryScreen />, { library });
    await screen.findByText("Me at the zoo");
    await userEvent.click(screen.getByRole("button", { name: "Add video" }));
    await userEvent.type(screen.getByLabelText("Video URL"), "https://youtu.be/jNQXAC9IVRw");
    await userEvent.click(screen.getByRole("button", { name: "Import" }));
    await vi.waitFor(() => expect(library.importVideo).toHaveBeenCalled());
    expect(library.importVideo).toHaveBeenCalledWith("https://youtu.be/jNQXAC9IVRw");
  });

  it("offers Retry only when failure.retryable is true", async () => {
    const library = fakeLibraryApi({
      listVideos: vi.fn().mockResolvedValue([
        {
          ...readyItem,
          title: "Dead video",
          processing_status: "failed",
          learning_status: "not_started",
          failure: { code: "transcript_unavailable", retryable: false, message: "none" },
        },
        {
          ...readyItem,
          library_item_id: "99999999-9999-9999-9999-999999999999",
          title: "Retryable video",
          processing_status: "failed",
          learning_status: "not_started",
          failure: { code: "processing_failed", retryable: true, message: "boom" },
        },
      ]),
    });
    renderWithProviders(<LibraryScreen />, { library });
    expect(await screen.findByText("Dead video")).toBeInTheDocument();
    const retryButtons = screen.getAllByRole("button", { name: /^Retry$/ });
    expect(retryButtons).toHaveLength(1);
  });

  it("shows safe failure copy without raw diagnostics", async () => {
    const library = fakeLibraryApi({
      listVideos: vi.fn().mockResolvedValue([
        {
          ...readyItem,
          title: "Broken",
          processing_status: "failed",
          failure: { code: "video_unavailable", retryable: false, message: "HTTP 404 (internal trace abc)" },
        },
      ]),
    });
    renderWithProviders(<LibraryScreen />, { library });
    expect(await screen.findByText(/The video is unavailable/)).toBeInTheDocument();
    expect(screen.queryByText(/internal trace/)).toBeNull();
  });
});

function fakeProgressApi(skills: LearnerSkillState[]): ProgressApi {
  return { loadSkills: vi.fn().mockResolvedValue(skills) } as unknown as ProgressApi;
}

describe("Progress", () => {
  it("shows only skills with sample_count > 0; no fake zeros for speaking/pronunciation", async () => {
    const skills: LearnerSkillState[] = [
      { user_id: "u", language_code: "en", skill: "listening", score: 0.5, confidence: 0.6, sample_count: 4, version: 1, updated_at: null },
      { user_id: "u", language_code: "en", skill: "speaking", score: 0, confidence: 0, sample_count: 0, version: 0, updated_at: null },
      { user_id: "u", language_code: "en", skill: "pronunciation", score: 0, confidence: 0, sample_count: 0, version: 0, updated_at: null },
    ];
    renderWithProviders(<ProgressScreen />, { progress: fakeProgressApi(skills) });
    expect(await screen.findByText("Listening")).toBeInTheDocument();
    expect(screen.queryByText("Speaking")).toBeNull();
    expect(screen.queryByText("Pronunciation")).toBeNull();
    expect(screen.getByText("4 samples")).toBeInTheDocument();
  });

  it("shows an empty state when no skill has evidence", async () => {
    renderWithProviders(<ProgressScreen />, { progress: fakeProgressApi([]) });
    expect(await screen.findByText("No assessed skills yet")).toBeInTheDocument();
  });

  it("shows a safe retry state on load failure", async () => {
    const progress = { loadSkills: vi.fn().mockRejectedValue(new Error("down")) } as unknown as ProgressApi;
    renderWithProviders(<ProgressScreen />, { progress });
    expect(await screen.findByText("Your progress could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("Import limits", () => {
  it("explains the new-video budget and the request rate limit without echoing server text", async () => {
    const { importErrorMessage } = await import("./LibraryScreen");
    const { ApiError } = await import("../../lib/api/errors");
    const budget = importErrorMessage(new ApiError("unknown" as never, 429, { code: "new_video_budget_exhausted", message: "internal" }));
    expect(budget).toContain("limit for importing new videos");
    expect(budget).not.toContain("internal");
    expect(importErrorMessage(new ApiError("unknown" as never, 429, { code: "import_rate_limited", message: "x" })))
      .toContain("Too many import requests");
    expect(importErrorMessage(new ApiError("unknown" as never, 400, { code: "other", message: "x" })))
      .toContain("could not be imported");
  });
});
