import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { MicrophoneError } from "../../lib/audio/pcmRecorder";
import { RealtimeScreen } from "./RealtimeScreen";
import type { CompanionTurn } from "./companionModels";

// No microphone: the Agent screen goes on typed through the text channel.
vi.mock("../../lib/audio/pcmRecorder", async original => ({
  ...await original<typeof import("../../lib/audio/pcmRecorder")>(),
  startPcmRecorder: vi.fn(async () => { throw new MicrophoneError("unavailable"); }),
}));
vi.mock("../../lib/audio/pcmPlayer", () => ({ createPcmPlayer: () => ({ enqueue: vi.fn(), flush: vi.fn(), close: vi.fn() }) }));

function turn(ticket: string, index: number): CompanionTurn {
  return { session_ticket: ticket, turn: index, max_turns: 30, finished: false,
    language_code: "en", support_language_code: "vi", entry: "home", library_item_id: null,
    topic: "Travel", learner_transcript: index ? "I travel every summer" : null,
    reply: "Tell me more.", reply_support: "Kể thêm nhé.",
    hints: { question: null, items: [], frame: null, model_sentence: null }, correction: null,
    used_items: [], next: "continue", audio: null, looked_up: [], follow_ups: [],
    practice_suggestion: null, weak_words: [], auto_hint_level: null, study_request: null, choices: [],
    grammar: null, natural: [], suggestions: [], actions: [] };
}

describe("ending a typed conversation", () => {
  it("finishes with the newest ticket after a typed turn", async () => {
    const companion = { getAgentConsent: vi.fn().mockResolvedValue({ status: "granted" }),
      start: vi.fn().mockResolvedValue(turn("opening", 0)),
      turnText: vi.fn().mockResolvedValue(turn("after-turn", 1)),
      finish: vi.fn().mockResolvedValue({ weak_words: [] }) };
    const container = { companion, config: { apiBaseUrl: "https://api.example.com" },
      gateway: { currentSession: vi.fn(async () => ({ userId: "u1", accessToken: "dummy" })) },
      lists: { list: vi.fn(async () => []) }, words: { list: vi.fn(async () => ({ words: [] })) } } as unknown as AppContainer;
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><ContainerProvider container={container}>
      <MemoryRouter initialEntries={["/agent?entry=home"]}><Routes>
        <Route path="/agent" element={<RealtimeScreen fullPage />} />
      </Routes></MemoryRouter>
    </ContainerProvider></QueryClientProvider>);
    await userEvent.type(await screen.findByRole("textbox", { name: "Type what you want to say" }), "I travel every summer");
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getAllByText("Tell me more.")).toHaveLength(2));  // the opening and the answer
    await userEvent.click(screen.getByRole("button", { name: "End" }));
    await waitFor(() => expect(companion.finish).toHaveBeenCalledTimes(1));
    expect(companion.start).toHaveBeenCalledWith("home", null);
    expect(companion.turnText).toHaveBeenCalledWith("opening", "I travel every summer", expect.any(Function));
    expect(companion.finish).toHaveBeenCalledWith("after-turn");
    expect(await screen.findByText("The conversation has ended.")).toBeInTheDocument();
  });
});
