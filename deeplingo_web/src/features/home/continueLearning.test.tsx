import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { ContinueLearningCard } from "./ContinueLearningCard";
import { parseContinueLearning, type ContinueLearningItem } from "./continueLearning";

const LIB = "11111111-1111-4111-8111-111111111111";
const SEG_A = "22222222-2222-4222-8222-222222222222";
const SEG_B = "33333333-3333-4333-8333-333333333333";
const TRACK = "44444444-4444-4444-8444-444444444444";
const region = { transcript_id: TRACK, start_segment_id: SEG_A, end_segment_id: SEG_B,
  start_ms: 20_000, end_ms: 40_000, segment_count: 5, preparation: null };
const item = { library_item_id: LIB, title: "Me at the zoo", thumbnail_url: null, duration_ms: 120_000,
  position_ms: 52_400, region, updated_at: "2026-10-20T10:00:00Z" };

describe("parseContinueLearning (M2.2)", () => {
  it("reads the server item, or null when there is nothing to resume", () => {
    expect(parseContinueLearning({ item: null })).toBeNull();
    expect(parseContinueLearning({ item })).toEqual({ library_item_id: LIB, title: "Me at the zoo", thumbnail_url: null,
      duration_ms: 120_000, position_ms: 52_400, region });
    expect(parseContinueLearning({ item: { ...item, region: null } })?.region).toBeNull();
  });

  it("rejects malformed responses instead of guessing", () => {
    for (const bad of [null, [], { item: [] }, { item: { ...item, library_item_id: "x" } }, { item: { ...item, title: 3 } },
      { item: { ...item, position_ms: -1 } }, { item: { ...item, region: { ...region, end_ms: 10 } } },
      { item: { ...item, position_ms: null, region: null } }]) {
      expect(() => parseContinueLearning(bad)).toThrow(ApiError);
    }
  });
});

function mount(getContinueLearning: () => Promise<ContinueLearningItem | null>) {
  const container = { playback: { getContinueLearning: vi.fn(getContinueLearning) } } as unknown as AppContainer;
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ContainerProvider container={container}>
          <ContinueLearningCard />
        </ContainerProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ContinueLearningCard (M2.2)", () => {
  it("links to Watch for the saved study part", async () => {
    mount(async () => parseContinueLearning({ item }));
    expect(await screen.findByRole("heading", { name: "Continue learning" })).toBeInTheDocument();
    expect(screen.getByText("Part 00:20–00:40 · 5 sentences")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Resume Me at the zoo" })).toHaveAttribute("href", `/library/videos/${LIB}/watch`);
  });

  it("shows the watch position when no part is saved", async () => {
    mount(async () => parseContinueLearning({ item: { ...item, region: null } }));
    expect(await screen.findByText("Stopped at 00:52")).toBeInTheDocument();
  });

  it("renders nothing with nothing to resume or when the server fails", async () => {
    const empty = vi.fn(async () => null);
    mount(empty);
    await vi.waitFor(() => expect(empty).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Continue learning" })).toBeNull();
    mount(async () => { throw new ApiError("server", 503, {}); });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByRole("heading", { name: "Continue learning" })).toBeNull();
  });
});
