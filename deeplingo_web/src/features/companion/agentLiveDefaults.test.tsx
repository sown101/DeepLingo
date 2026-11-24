import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { AgentConversation } from "./AgentConversation";
import { AgentScreen } from "./AgentScreen";
import { parseCompanionTurn } from "./companionModels";

beforeAll(async () => { await import("./RealtimeScreen"); });

const recorder = { takeChunk: vi.fn(() => new Int16Array([1, 2])), dispose: vi.fn() };
vi.mock("../../lib/audio/pcmRecorder", async original => ({
  ...await original<typeof import("../../lib/audio/pcmRecorder")>(), startPcmRecorder: vi.fn(async () => recorder),
}));
vi.mock("../../lib/audio/pcmPlayer", () => ({ createPcmPlayer: () => ({ enqueue: vi.fn(), flush: vi.fn(), close: vi.fn() }) }));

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
  open() { this.readyState = 1; this.onopen?.(); }
  receive(data: unknown) { this.onmessage?.({ data: JSON.stringify(data) }); }
  audio() { return this.sent.filter(item => typeof item !== "string").length; }
}

beforeEach(() => { vi.stubGlobal("WebSocket", Socket); Socket.last = null; vi.clearAllMocks(); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

const opening = parseCompanionTurn({ session_ticket: "t1", expires_at: "2026-10-12T10:00:00Z", turn: 0, max_turns: 20,
  finished: false, language_code: "en", support_language_code: "vi", entry: "video", library_item_id: null, topic: "Video",
  learner_transcript: null, reply: "What happens in this part?", reply_support: "Chuyện gì xảy ra?",
  hints: { question: null, items: [], frame: null, model_sentence: null }, correction: null, used_items: [],
  next: "continue", audio: null, audio_status: "unavailable" });

function container() {
  return {
    config: { apiBaseUrl: "https://api.example.com" },
    gateway: { currentSession: vi.fn(async () => ({ userId: "u1", accessToken: "dummy" })) },
    companion: { getAgentConsent: vi.fn(async () => ({ status: "granted" })), start: vi.fn(async () => opening) },
    lists: { list: vi.fn(async () => []) },
    words: { list: vi.fn(async () => ({ words: [] })) },
  } as unknown as AppContainer & { companion: { start: ReturnType<typeof vi.fn> } };
}

function renderWith(ui: React.ReactNode, path = "/home") {
  const app = container();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={app}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></ContainerProvider>
  </QueryClientProvider>);
  return app;
}

async function startLive() {
  await userEvent.click(await screen.findByRole("button", { name: "Start talking" }));
  await waitFor(() => expect(Socket.last).not.toBeNull());
  const socket = Socket.last!;
  act(() => socket.open());
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  act(() => socket.receive({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }));
  return socket;
}

describe("one Tata screen everywhere", () => {
  it("renders the stage in the panel, in its narrow form", async () => {
    renderWith(<AgentConversation entry="home" item={null} />);
    await screen.findByRole("button", { name: "Start talking" });
    expect(screen.getByRole("button", { name: "Type instead" })).toBeInTheDocument();
    expect(document.querySelectorAll(".agent-voice.agent-voice--compact")).toHaveLength(1);
  });

  it("renders the same stage on the Agent page", async () => {
    renderWith(<AgentScreen />, "/agent?entry=home");
    await waitFor(() => expect(Socket.last).not.toBeNull());  // the Agent page starts speaking when it opens
    act(() => { Socket.last!.open(); Socket.last!.receive({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }); });
    expect(await screen.findByRole("button", { name: "Type instead" })).toBeInTheDocument();
    expect(document.querySelectorAll(".agent-voice")).toHaveLength(1);
    expect(document.querySelector(".agent-voice--compact")).toBeNull();
  });

  it("in the panel, the keyboard pauses the microphone (no audio is sent) and the microphone closes the keyboard", async () => {
    renderWith(<AgentConversation entry="home" item={null} />);
    const socket = await startLive();
    act(() => vi.advanceTimersByTime(100));
    const spoken = socket.audio();
    expect(spoken).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Type instead" }));
    expect(screen.getByRole("textbox", { name: "Type what you want to say" })).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(500));
    expect(socket.audio()).toBe(spoken);  // keystrokes cannot be heard as speech
    await userEvent.click(screen.getByRole("button", { name: "Speak instead" }));
    expect(screen.queryByRole("textbox", { name: "Type what you want to say" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pause microphone" })).toHaveAttribute("aria-pressed", "true");
    act(() => vi.advanceTimersByTime(100));
    expect(socket.audio()).toBeGreaterThan(spoken);
  });

  it("in the panel, starting by typing opens Live with the microphone paused and the keyboard open", async () => {
    renderWith(<AgentConversation entry="home" item={null} />);
    await userEvent.click(await screen.findByRole("button", { name: "Type instead" }));
    await waitFor(() => expect(Socket.last).not.toBeNull());
    const socket = Socket.last!;
    act(() => socket.open());
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    act(() => socket.receive({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }));
    act(() => vi.advanceTimersByTime(500));
    expect(socket.audio()).toBe(0);
    await userEvent.type(screen.getByRole("textbox", { name: "Type what you want to say" }), "Xin chào{Enter}");
    const typed = socket.sent.filter((item): item is string => typeof item === "string").map(item => JSON.parse(item))
      .filter(item => item.type === "typed");
    expect(typed).toEqual([{ type: "typed", text: "Xin chào" }]);
    // Sending goes back to speaking.
    act(() => vi.advanceTimersByTime(100));
    expect(socket.audio()).toBeGreaterThan(0);
  });

  it("keeps the video context and the practice tools when the video panel goes on typed", async () => {
    const watching = { item: "owned-video", segmentId: () => "current-segment", onTalk: vi.fn() };
    const onPractice = vi.fn();
    const app = renderWith(<AgentConversation entry="video" item={watching.item} watching={watching} onPractice={onPractice} />);
    await userEvent.click(await screen.findByRole("button", { name: "Start talking" }));
    await waitFor(() => expect(Socket.last).not.toBeNull());
    act(() => { Socket.last!.open(); Socket.last!.receive({ type: "error", code: "realtime_limit", message: "x" }); });
    expect(await screen.findByText("You have used today's speaking time. You can still type.")).toBeVisible();
    await waitFor(() => expect(app.companion.start).toHaveBeenCalledWith("video", "owned-video", { segment_id: "current-segment" }));
    expect(watching.onTalk).toHaveBeenCalled();
    expect(await screen.findByText("What happens in this part?")).toBeInTheDocument();
    expect(document.querySelectorAll(".agent-voice")).toHaveLength(1);
  });
});
