import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { VideoDetailScreen } from "./VideoDetailScreen";

vi.mock("../coverage/CoverageViews", () => ({ VideoCoverageCard: () => <p>Video coverage</p> }));

describe("Video detail actions", () => {
  it.each(["ready", "processing", "failed"])("keeps Watch, Dictation, Shadowing and preparation for %s without retired cards", async status => {
    const container = { library: { getVideo: async () => ({ title: "A video", language_code: "en",
      processing_status: "ready", learning_status: status }) }, playback: { getWorkspace: async () => ({ position_ms: 0 }) } } as unknown as AppContainer;
    const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(<MemoryRouter initialEntries={["/library/videos/video"]}>
      <QueryClientProvider client={query}><ContainerProvider container={container}><Routes>
        <Route path="/library/videos/:libraryItemId" element={<VideoDetailScreen />} />
      </Routes></ContainerProvider></QueryClientProvider>
    </MemoryRouter>);
    await screen.findByRole("heading", { name: "A video" });
    expect(screen.getByRole("link", { name: "Watch" })).toHaveAttribute("href", "/library/videos/video/watch");
    expect(screen.getByRole("link", { name: "Dictation" })).toHaveAttribute("href", "/library/videos/video/watch?mode=dictation");
    expect(screen.getByRole("link", { name: "Shadowing" })).toHaveAttribute("href", "/library/videos/video/watch?mode=shadowing");
    expect(screen.getByText("Video coverage")).toBeVisible();
    expect(screen.getByRole("heading", { name: status === "ready" ? "Ready for practice" : status === "processing" ? "Preparing learning material" : "Preparation failed" })).toBeVisible();
    expect(screen.queryAllByRole("link", { name: /Learn from this video|Speak with chosen words|Talk about it/ })).toHaveLength(0);
    view.unmount(); query.clear();
  });
});
