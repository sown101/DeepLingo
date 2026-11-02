import { StrictMode } from "react";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { AgentScreen } from "./AgentScreen";

const recorder = { takeChunk: vi.fn(() => new Int16Array([1, 2])), dispose: vi.fn() };
const player = { enqueue: vi.fn(), flush: vi.fn(), close: vi.fn() };
vi.mock("../../lib/audio/pcmRecorder", async original => ({
  ...await original<typeof import("../../lib/audio/pcmRecorder")>(), startPcmRecorder: vi.fn(async () => recorder),
}));
vi.mock("../../lib/audio/pcmPlayer", () => ({ createPcmPlayer: () => player }));

class Socket {
  static OPEN = 1;
  static last: Socket | null = null;
  readyState = 0;
  binaryType = "blob";
  sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  constructor() { Socket.last = this; }
  send(data: string | ArrayBuffer) { this.sent.push(data); }
  close(code = 1000) { this.readyState = 3; this.onclose?.({ code }); }
  receive(data: unknown) { this.onmessage?.({ data: JSON.stringify(data) }); }
}

beforeEach(() => { vi.stubGlobal("WebSocket", Socket); Socket.last = null; vi.clearAllMocks(); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["language-profile"], { learning_language: "en" });
  const words = { list: vi.fn(async () => ({ words: [
    { conceptId: "1", text: "airport", languageCode: "en", saved: true, status: "active", rung: 0 },
    { conceptId: "2", text: "paused word", languageCode: "en", saved: true, status: "suspended", rung: 0 },
    { conceptId: "3", text: "unsaved word", languageCode: "en", saved: false, status: "active", rung: 0 },
  ] })) };
  const container = {
    config: { apiBaseUrl: "https://api.example.com" },
    gateway: { currentSession: vi.fn(async () => ({ userId: "u1", accessToken: "dummy" })) },
    companion: { getAgentConsent: vi.fn(async () => ({ status: "granted" })), scenarios: vi.fn(async () => [
      { id: "hotel", title: "Missing reservation", context: "The reservation is missing.",
        roles: ["Guest", "Receptionist"], goals: ["Confirm your booking.", "Offer a solution."] },
    ]) },
    lists: { list: vi.fn(async () => [{ id: "book", name: "Travel", languageCode: "en" }]) }, words,
  } as unknown as AppContainer;
  render(<StrictMode><QueryClientProvider client={client}><ContainerProvider container={container}>
    <MemoryRouter initialEntries={["/agent?mode=voice"]}><AgentScreen /></MemoryRouter>
  </ContainerProvider></QueryClientProvider></StrictMode>);
  return { words };
}

it("opens the focused Agent design with three practice modes and real saved words, without starting audio", async () => {
  const { words } = mount();
  await screen.findByText("airport");
  expect(screen.queryByText("paused word")).not.toBeInTheDocument();
  expect(screen.queryByText("unsaved word")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Speak for one minute" })).toHaveAttribute("href", "/agent?mode=voice&practice=jam");
  expect(screen.getByRole("button", { name: "Start talking" })).toBeEnabled();
  expect(screen.queryByText("Live voice")).not.toBeInTheDocument();
  expect(Socket.last).toBeNull();
  expect(words.list).toHaveBeenCalledWith("en", undefined);
  await userEvent.click(screen.getByRole("link", { name: "Roleplay" }));
  expect(await screen.findByRole("combobox", { name: "Situation" })).toBeInTheDocument();
  expect(await screen.findByRole("combobox", { name: "Your role" })).toHaveValue("0");
  expect(screen.getByText(/Confirm your booking/)).toBeVisible();
  expect(await screen.findByRole("combobox", { name: "Topic" })).toBeInTheDocument();
  expect(Socket.last).toBeNull();
});

it("swaps roles before starting and sends only the selected server scenario and role flag", async () => {
  mount();
  await userEvent.click(screen.getByRole("link", { name: "Roleplay" }));
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Your role" }), "1");
  expect(screen.getByText(/Offer a solution/)).toBeVisible();
  expect(Socket.last).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
  const socket = Socket.last!;
  act(() => { socket.readyState = 1; socket.onopen?.(); });
  const start = socket.sent.filter((item): item is string => typeof item === "string").map(item => JSON.parse(item)).find(item => item.type === "start");
  expect(start).toMatchObject({ scenario_id: "hotel", swap_roles: true });
  expect(start).not.toHaveProperty("roles");
  expect(start).not.toHaveProperty("prompt");
});

it("pauses PCM transmission from the design's microphone button and resumes only on another press", async () => {
  mount();
  await userEvent.click(await screen.findByRole("button", { name: "Start talking" }));
  const socket = Socket.last!;
  act(() => { socket.readyState = 1; socket.onopen?.(); });
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  act(() => socket.receive({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }));
  act(() => vi.advanceTimersByTime(100));
  const count = () => socket.sent.filter(message => typeof message !== "string").length;
  expect(count()).toBeGreaterThan(0);
  await userEvent.click(screen.getByRole("link", { name: "Free conversation" }));
  expect(recorder.dispose).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Pause microphone" }));
  const before = count();
  act(() => vi.advanceTimersByTime(500));
  expect(count()).toBe(before);
  await userEvent.click(screen.getByRole("button", { name: "Resume microphone" }));
  act(() => vi.advanceTimersByTime(100));
  expect(count()).toBeGreaterThan(before);
  await userEvent.click(screen.getByRole("button", { name: "End" }));
  expect(recorder.dispose).toHaveBeenCalled();
  act(() => {
    socket.receive({ type: "ended", reason: "learner_ended", follow_ups: [] });
    socket.close();
  });
  expect(screen.getByRole("button", { name: "Start again" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
