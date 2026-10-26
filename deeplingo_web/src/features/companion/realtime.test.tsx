import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { parseRealtimeEvent, realtimeUrl, RealtimeSession } from "./realtimeClient";
import { RealtimeScreen } from "./RealtimeScreen";

const recorder = { takeChunk: vi.fn(() => new Int16Array(1600)), stop: vi.fn(), dispose: vi.fn() };
const player = { enqueue: vi.fn(), flush: vi.fn(), close: vi.fn() };

vi.mock("../../lib/audio/pcmRecorder", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../lib/audio/pcmRecorder")>()),
  startPcmRecorder: vi.fn(async () => recorder),
}));
vi.mock("../../lib/audio/pcmPlayer", () => ({ createPcmPlayer: () => player }));

class FakeSocket {
  static OPEN = 1;
  static last: FakeSocket | null = null;
  readyState = 0;
  binaryType = "blob";
  sent: (string | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  constructor(readonly url: string) {
    FakeSocket.last = this;
  }

  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }

  close(code = 1000) {
    this.readyState = 3;
    this.onclose?.({ code });
  }

  // test helpers
  open() {
    this.readyState = 1;
    this.onopen?.();
  }

  receive(data: unknown) {
    this.onmessage?.({ data: typeof data === "string" || data instanceof ArrayBuffer ? data : JSON.stringify(data) });
  }

  json(): Record<string, unknown>[] {
    return this.sent.filter((item): item is string => typeof item === "string").map((item) => JSON.parse(item));
  }
}

beforeEach(() => {
  vi.stubGlobal("WebSocket", FakeSocket);
  FakeSocket.last = null;
  vi.clearAllMocks();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("realtime event parsing", () => {
  it("accepts the backend events", () => {
    expect(parseRealtimeEvent(JSON.stringify({ type: "ready", max_seconds: 600, input_sample_rate: 16000,
      language_code: "en", topic: "Summer jobs", memory_status: "on" })))
      .toEqual({ type: "ready", max_seconds: 600, topic: "Summer jobs", language_code: "en" });
    expect(parseRealtimeEvent(JSON.stringify({ type: "audio_format", sample_rate: 24000, encoding: "pcm_s16le",
      channels: 1 }))).toEqual({ type: "audio_format", sample_rate: 24000 });
    expect(parseRealtimeEvent(JSON.stringify({ type: "correction", quote: "I goed", suggestion: "I went",
      note: "Thử lại nhé." }))?.type).toBe("correction");
    const hint = parseRealtimeEvent(JSON.stringify({ type: "hint", question: "Bạn thích gì?", frame: "I like ___.",
      frame_reason: "Dùng like.", model_sentence: "I like tea.", items: [{ id: "c1", text: "tea", meaning: "trà" },
        { id: "", text: "bad" }] }));
    expect(hint?.type === "hint" && hint.hint.items).toEqual([{ id: "c1", text: "tea", meaning: "trà" }]);
  });

  it("drops malformed, unknown or unsafe events", () => {
    expect(parseRealtimeEvent("not json")).toBeNull();
    expect(parseRealtimeEvent(JSON.stringify({ type: "surprise" }))).toBeNull();
    expect(parseRealtimeEvent(JSON.stringify({ type: "audio_format", sample_rate: 1 }))).toBeNull();
    expect(parseRealtimeEvent(JSON.stringify({ type: "correction", quote: "x", suggestion: "" }))).toBeNull();
    expect(parseRealtimeEvent(JSON.stringify({ type: "transcript", role: "system", text: "x" }))).toBeNull();
    const lookup = parseRealtimeEvent(JSON.stringify({ type: "looked_up", word: "farm", entries: [{
      headword: "farm", senses: [{ text: "A place for crops." }], source_name: "Wiktionary",
      source_url: "javascript:alert(1)" }] }));
    expect(lookup?.type === "looked_up" && lookup.lookup.entries[0].source_url).toBeNull();
  });

  it("builds a websocket URL from the API base", () => {
    expect(realtimeUrl("https://api.example.com/")).toBe("wss://api.example.com/learner/me/companion/realtime");
    expect(realtimeUrl("http://localhost:8000")).toBe("ws://localhost:8000/learner/me/companion/realtime");
  });
});

describe("realtime session", () => {
  it("sends the token in the first message, never in the URL, and splits audio into one-second frames", () => {
    const session = new RealtimeSession("wss://api.example.com/learner/me/companion/realtime",
      { onEvent: vi.fn(), onAudio: vi.fn(), onClosed: vi.fn() });
    session.open("a.b.c", { entry: "home", library_item_id: null, day: "2026-10-17" });
    const socket = FakeSocket.last!;
    socket.open();
    expect(socket.url).not.toContain("a.b.c");
    expect(socket.json()).toEqual([{ type: "auth", token: "a.b.c" },
      { type: "start", entry: "home", day: "2026-10-17" }]);
    session.sendAudio(new Int16Array(40_000));
    const frames = socket.sent.filter((item) => item instanceof ArrayBuffer) as ArrayBuffer[];
    expect(frames.map((frame) => frame.byteLength)).toEqual([32_000, 32_000, 16_000]);
  });
});

function renderAt(path: string) {
  const container = {
    config: { apiBaseUrl: "https://api.example.com" },
    gateway: { currentSession: vi.fn().mockResolvedValue({ userId: "u1", accessToken: "a.b.c" }) },
    plan: {},
  } as unknown as AppContainer;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ContainerProvider container={container}>
        <MemoryRouter initialEntries={[path]}>
          <Routes><Route path="/companion/realtime" element={<RealtimeScreen />} /></Routes>
        </MemoryRouter>
      </ContainerProvider>
    </QueryClientProvider>,
  );
}

describe("RealtimeScreen", () => {
  it("runs a conversation: transcripts, audio, hint, correction, interruption and the end", async () => {
    renderAt("/companion/realtime?entry=home");
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    const socket = FakeSocket.last!;
    act(() => socket.open());
    act(() => socket.receive({ type: "ready", max_seconds: 600, language_code: "en", topic: "Summer jobs" }));
    expect(screen.getByText("Topic: Summer jobs")).toBeInTheDocument();

    act(() => {
      socket.receive({ type: "audio_format", sample_rate: 24000 });
      socket.receive(new Int16Array(4).buffer);
      socket.receive({ type: "transcript", role: "companion", text: "Hi! Do you " });
      socket.receive({ type: "transcript", role: "companion", text: "like summer?" });
      socket.receive({ type: "turn_complete" });
      socket.receive({ type: "transcript", role: "learner", text: "I goed to work." });
      socket.receive({ type: "correction", quote: "I goed", suggestion: "I went", note: "Thử lại nhé." });
      socket.receive({ type: "interrupted" });
    });
    expect(player.enqueue).toHaveBeenCalledWith(expect.any(Int16Array), 24000);
    expect(player.flush).toHaveBeenCalled();
    expect(screen.getByText("Hi! Do you like summer?")).toBeInTheDocument();
    expect(screen.getByText("I went", { exact: false })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Hint" }));
    expect(socket.json()).toContainEqual({ type: "help" });
    act(() => socket.receive({ type: "hint", question: "Bạn làm gì?", frame: "I worked at ___.",
      frame_reason: "Dùng quá khứ.", model_sentence: "I worked at a farm.", items: [] }));
    expect(screen.getByText("Example: I worked at a farm.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "End" }));
    expect(socket.json()).toContainEqual({ type: "end" });
    act(() => {
      socket.receive({ type: "ended", reason: "learner_ended", remembered: false, follow_ups: [] });
      socket.close(1000);
    });
    expect(screen.getByText("You ended the conversation.")).toBeInTheDocument();
    expect(recorder.dispose).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Start again" })).toBeInTheDocument();
  });

  it("explains a refusal for an account without access", async () => {
    renderAt("/companion/realtime?entry=home");
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    const socket = FakeSocket.last!;
    act(() => {
      socket.open();
      socket.receive({ type: "error", code: "realtime_not_available", message: "x" });
      socket.close(4403);
    });
    expect(screen.getByRole("alert")).toHaveTextContent("not open for this account");
  });

  it("reports a dropped connection without blaming the learner", async () => {
    renderAt("/companion/realtime?entry=home");
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    act(() => FakeSocket.last!.close(1006));
    expect(screen.getByRole("alert")).toHaveTextContent("unavailable right now");
  });

  it("rejects an invalid link", () => {
    renderAt("/companion/realtime?entry=video&item=nope");
    expect(screen.getByRole("alert")).toHaveTextContent("not valid");
  });
});
