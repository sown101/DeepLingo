import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { MyWord } from "../words/wordsModels";
import { SpeakingPracticeScreen } from "./SpeakingPracticeScreen";

const recorder = { takeChunk: vi.fn(() => new Int16Array(1600)), dispose: vi.fn() };
const player = { enqueue: vi.fn(), flush: vi.fn(), close: vi.fn() };
const startRecorder = vi.fn(async () => recorder);
vi.mock("../../lib/audio/pcmRecorder", async (original) => ({
  ...(await original<typeof import("../../lib/audio/pcmRecorder")>()), startPcmRecorder: () => startRecorder(),
}));
vi.mock("../../lib/audio/pcmPlayer", () => ({ createPcmPlayer: () => player }));

class Socket {
  static OPEN = 1;
  static last: Socket | null = null;
  readyState = 0;
  binaryType = "blob";
  sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  constructor(readonly url: string) { Socket.last = this; }
  send(value: string | ArrayBuffer) { this.sent.push(value); }
  close(code = 1000) { this.readyState = 3; this.onclose?.({ code }); }
  open() { this.readyState = 1; this.onopen?.(); }
  receive(value: unknown) { this.onmessage?.({ data: value instanceof ArrayBuffer ? value : JSON.stringify(value) }); }
}

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
function word(n: number, text: string, status: MyWord["status"]): MyWord {
  return { conceptId: id(n), languageCode: "en", text, kind: "vocabulary", gloss: null, list: "saved", saved: true,
    saveSource: "import", addedAt: null, nextReviewAt: null, status, explicit: true, priority: 40,
    levelLabel: null, rung: 0, aboveLevel: false };
}
const waiting = word(1, "airport", "backlog"), active = word(2, "travel", "active");

function Move() {
  const navigate = useNavigate();
  return <button onClick={() => navigate("/companion/speak?entry=video&item=" + id(99))}>Another video</button>;
}
function mount(items: MyWord[] = [waiting, active], path = "/companion/speak?entry=home", fail = false) {
  const list = vi.fn(async () => { if (fail) throw new Error("offline"); return { words: items, summary: null }; });
  const container = { config: { apiBaseUrl: "/api/v1/v3" },
    gateway: { currentSession: async () => ({ userId: "u1", accessToken: "a.b.c" }) },
    onboarding: { loadProfile: async () => ({ learning_language: "en", support_language: "vi" }) },
    words: { list }, plan: {},
  } as unknown as AppContainer;
  render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={container}><Move /><Routes><Route path="/companion/speak" element={<SpeakingPracticeScreen />} /></Routes></ContainerProvider>
  </QueryClientProvider></MemoryRouter>);
  return list;
}
async function chooseWaiting() {
  await userEvent.click(await screen.findByRole("checkbox", { name: /^airport/ }));
  await userEvent.click(screen.getByRole("checkbox", { name: /I agree to stream/ }));
  await userEvent.click(screen.getByRole("button", { name: "Continue to speaking" }));
}

beforeEach(() => { vi.stubGlobal("WebSocket", Socket); Socket.last = null; vi.clearAllMocks(); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("L2 selected-word speaking", () => {
  it("requires an explicit word choice and session consent before opening the microphone", async () => {
    mount();
    await screen.findByRole("checkbox", { name: /^airport/ });
    const proceed = screen.getByRole("button", { name: "Continue to speaking" });
    expect(proceed).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /^airport/ }));
    expect(proceed).toBeDisabled();
    expect(startRecorder).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("checkbox", { name: /I agree to stream/ }));
    expect(proceed).toBeEnabled();
    expect(startRecorder).not.toHaveBeenCalled();
    expect(screen.getByText(/does not save an audio recording/)).toBeInTheDocument();
  });

  it("sends an explicitly chosen backlog word, relays audio and disposes the mic on end", async () => {
    const list = mount();
    await chooseWaiting();
    expect(screen.getByRole("heading", { name: "Speak with your companion" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Start$/ }));
    const socket = Socket.last!;
    expect(socket.url).toMatch(/^wss?:\/\//);
    expect(socket.url).not.toContain("a.b.c");
    act(() => socket.open());
    const messages = socket.sent.filter((v): v is string => typeof v === "string").map((v) => JSON.parse(v));
    expect(messages[1]).toMatchObject({ entry: "home", target_concept_ids: [waiting.conceptId] });
    expect(list).toHaveBeenCalledWith("en");
    vi.useFakeTimers();
    act(() => socket.receive({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }));
    act(() => vi.advanceTimersByTime(100));
    expect(socket.sent.some((v) => v instanceof ArrayBuffer)).toBe(true);
    act(() => socket.receive(new Int16Array(4).buffer));
    expect(player.enqueue).toHaveBeenCalled();
    act(() => socket.receive({ type: "ended", reason: "learner_ended", remembered: false, follow_ups: [] }));
    expect(recorder.dispose).toHaveBeenCalled();
    expect(player.close).toHaveBeenCalled();
  });

  it("offers active and backlog words, with paused, known and other-language words excluded", async () => {
    mount([waiting, active, word(3, "paused", "suspended"), word(4, "known", "known"),
      { ...word(5, "飞机", "backlog"), languageCode: "zh" }]);
    await screen.findByRole("checkbox", { name: /^airport/ });
    expect(screen.getByRole("checkbox", { name: /^travel/ })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: /paused|known|飞机/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Waiting words stay waiting/)).toBeInTheDocument();
  });

  it("limits a session to twelve chosen words", async () => {
    mount(Array.from({ length: 13 }, (_, n) => word(n + 1, `word${n + 1}`, "backlog")));
    for (let n = 1; n <= 12; n++) await userEvent.click(await screen.findByRole("checkbox", { name: new RegExp(`^word${n} ·`) }));
    expect(screen.getByRole("checkbox", { name: /^word13 ·/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /^word1 ·/ }));
    expect(screen.getByRole("checkbox", { name: /^word13 ·/ })).toBeEnabled();
  });

  it("changing selection closes the session and requires fresh consent", async () => {
    mount(); await chooseWaiting();
    await userEvent.click(screen.getByRole("button", { name: /^Start$/ }));
    const socket = Socket.last!; act(() => socket.open());
    await userEvent.click(screen.getByRole("button", { name: "Choose other words" }));
    expect(socket.readyState).toBe(3); expect(recorder.dispose).toHaveBeenCalled();
    expect(screen.getByRole("checkbox", { name: /I agree to stream/ })).not.toBeChecked();
  });

  it("changing video resets consent and closes the previous conversation", async () => {
    mount(); await chooseWaiting();
    await userEvent.click(screen.getByRole("button", { name: /^Start$/ }));
    const socket = Socket.last!; act(() => socket.open());
    await userEvent.click(screen.getByRole("button", { name: "Another video" }));
    expect(await screen.findByRole("heading", { name: "Choose words to speak with" })).toBeInTheDocument();
    expect(socket.readyState).toBe(3);
    expect(screen.getByRole("checkbox", { name: /I agree to stream/ })).not.toBeChecked();
  });

  it("does not open audio for empty targets or a failed read", async () => {
    mount([], undefined, true);
    expect(await screen.findByRole("alert")).toHaveTextContent("Your words could not be loaded");
    expect(startRecorder).not.toHaveBeenCalled();
  });

  it("explains how to add words when the selection is empty", async () => {
    mount([]);
    expect(await screen.findByRole("link", { name: "Add words to My words" })).toHaveAttribute("href", "/words");
    expect(startRecorder).not.toHaveBeenCalled();
  });
});
