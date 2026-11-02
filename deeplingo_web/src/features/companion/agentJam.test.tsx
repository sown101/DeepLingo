import { StrictMode } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { parseJamReport, parseJamSession } from "../speaking/speakingModels";
import { reportPayload, sessionPayload } from "../../test/speakingFixtures";
import { AgentScreen } from "./AgentScreen";

const microphone = vi.hoisted(() => ({ start: vi.fn() }));
vi.mock("../../lib/audio/pcmRecorder", async original => ({
  ...await original<typeof import("../../lib/audio/pcmRecorder")>(), startPcmRecorder: microphone.start,
}));
vi.mock("./RealtimeScreen", () => ({ RealtimeScreen: () => <div>Free conversation stage</div> }));

function recorder() {
  return { takeChunk: vi.fn(() => new Int16Array(16_000)), stop: vi.fn(() => new Int16Array(32_000)), dispose: vi.fn() };
}

beforeEach(() => { microphone.start.mockReset().mockImplementation(async () => recorder()); });
afterEach(() => vi.useRealTimers());

function Location() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

function mount(path = "/agent?mode=voice&practice=jam") {
  const speaking = {
    listJamTopics: vi.fn(async () => [{ id: "nature-season", category: "nature", title: "Mùa bạn thích nhất" }]),
    startJam: vi.fn(async () => parseJamSession(sessionPayload)),
    sendJamChunk: vi.fn(async () => ({ sequence: 0, text: "My favourite season is autumn", used_hint_ids: [], suggested_hint_ids: ["h-prefer"] })),
    finishJam: vi.fn(async () => parseJamReport(reportPayload)),
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<StrictMode><QueryClientProvider client={client}>
    <ContainerProvider container={{ speaking } as unknown as AppContainer}>
      <MemoryRouter initialEntries={[path]}><AgentScreen /><Location /></MemoryRouter>
    </ContainerProvider>
  </QueryClientProvider></StrictMode>);
  return speaking;
}

async function prepare() {
  fireEvent.click(await screen.findByRole("button", { name: "Mùa bạn thích nhất" }));
  return screen.findByRole("button", { name: /Start speaking/ });
}

it("keeps JAM in the Agent frame and preserves the prepared topic when its active tab is pressed", async () => {
  const speaking = mount("/agent?mode=voice");
  const modes = screen.getByRole("navigation", { name: "Agent modes" });
  fireEvent.click(screen.getByRole("link", { name: "Speak for one minute" }));
  const begin = await prepare();
  expect(screen.getByTestId("location")).toHaveTextContent("/agent?mode=voice&practice=jam");
  expect(screen.getByRole("navigation", { name: "Agent modes" })).toBe(modes);
  expect(screen.getByRole("link", { name: "Speak for one minute" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("link", { name: "Free conversation" })).not.toHaveAttribute("aria-current");
  fireEvent.click(screen.getByRole("link", { name: "Speak for one minute" }));
  expect(screen.getByRole("button", { name: /Start speaking/ })).toBe(begin);
  expect(speaking.startJam).toHaveBeenCalledTimes(1);
  expect(microphone.start).not.toHaveBeenCalled();
});

it("disposes microphone permission granted after switching from JAM to free conversation", async () => {
  let grant!: (value: ReturnType<typeof recorder>) => void;
  microphone.start.mockReturnValue(new Promise(resolve => { grant = resolve; }));
  const speaking = mount();
  fireEvent.click(await prepare());
  expect(microphone.start).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("link", { name: "Free conversation" }));
  await screen.findByText("Free conversation stage");
  const capture = recorder();
  await act(async () => { grant(capture); });
  expect(capture.dispose).toHaveBeenCalledTimes(1);
  expect(speaking.sendJamChunk).not.toHaveBeenCalled();
  expect(speaking.finishJam).not.toHaveBeenCalled();
});

it("keeps the countdown, requested hint ladder and server pronunciation report inside Agent", async () => {
  const speaking = mount();
  const begin = await prepare();
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "setTimeout", "clearTimeout", "performance"] });
  await act(async () => { fireEvent.click(begin); });
  await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
  expect(screen.getByRole("timer")).toHaveTextContent("60s");
  await act(async () => { await vi.advanceTimersByTimeAsync(6100); });
  expect(screen.getByText("Need a hint?")).toBeInTheDocument();
  expect(screen.queryByText("I prefer autumn.")).not.toBeInTheDocument();
  const remaining = screen.getByRole("timer").textContent;
  fireEvent.click(screen.getByRole("button", { name: "Hint" }));
  expect(screen.getByText("What is one example you could describe?")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "More help" }));
  expect(screen.getByText("prefer")).toBeVisible();
  expect(screen.queryByText("I prefer autumn.")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "More help" }));
  expect(screen.getByText("I ___ autumn.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "More help" }));
  expect(screen.getByText("I prefer autumn.")).toBeVisible();
  expect(screen.getByRole("timer")).toHaveTextContent(remaining!);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Finish" })); });
  expect(screen.getByText("Bạn nói rất tự nhiên.")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Pronunciation" })).toBeInTheDocument();
  expect(screen.getByText("they turn")).toBeInTheDocument();
  expect(screen.getByTestId("location")).toHaveTextContent("/agent?mode=voice&practice=jam");
  expect(speaking.sendJamChunk).not.toHaveBeenCalled();
  expect(speaking.finishJam).toHaveBeenCalledTimes(1);
});

it("stops the acquired microphone and countdown when changing the Agent mode", async () => {
  const capture = recorder();
  microphone.start.mockResolvedValue(capture);
  const speaking = mount();
  const begin = await prepare();
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] });
  await act(async () => { fireEvent.click(begin); });
  fireEvent.click(screen.getByRole("link", { name: "Free conversation" }));
  await act(async () => { await vi.advanceTimersByTimeAsync(61_000); });
  expect(capture.dispose).toHaveBeenCalledTimes(1);
  expect(microphone.start).toHaveBeenCalledTimes(1);
  expect(speaking.sendJamChunk).not.toHaveBeenCalled();
  expect(speaking.finishJam).not.toHaveBeenCalled();
});
