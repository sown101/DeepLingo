import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { CompanionScreen } from "./CompanionScreen";
import { parseCompanionTurn } from "./companionModels";

const ITEM = "11111111-1111-1111-1111-111111111111";

// Mirrors backend CompanionTurnView (ADR-018).
export const companionTurn = {
  session_ticket: "signed.ticket.value",
  expires_at: "2026-10-12T10:00:00Z",
  turn: 0,
  max_turns: 20,
  finished: false,
  language_code: "en",
  support_language_code: "vi",
  entry: "video",
  library_item_id: ITEM,
  topic: "Neil's difficult summer job",
  learner_transcript: null,
  reply: "Have you ever had a difficult job?",
  reply_support: "Bạn đã bao giờ có một công việc khó khăn chưa?",
  hints: {
    question: "Bạn có thể kể về một công việc khó.",
    items: [{ id: "c1", text: "difficult", meaning: "khó khăn" }],
    frame: { frame: "Yes, I had a ___ job.", reason: "Dùng 'had' cho việc đã qua." },
    model_sentence: "Yes, I had a difficult job.",
  },
  correction: null,
  used_items: [],
  next: "continue",
  audio: { mime_type: "audio/mpeg", base64: "SUQz" },
  audio_status: "ready",
};

describe("companion turn parsing", () => {
  it("accepts the backend shape", () => {
    const turn = parseCompanionTurn(companionTurn);
    expect(turn.hints.items[0].text).toBe("difficult");
    expect(turn.audio?.mime_type).toBe("audio/mpeg");
  });

  it("accepts a finished turn without ticket and a text-only turn", () => {
    const finished = parseCompanionTurn({ ...companionTurn, finished: true, session_ticket: null, expires_at: null,
      audio: null, audio_status: "unavailable" });
    expect(finished.finished).toBe(true);
    expect(finished.audio).toBeNull();
  });

  it("rejects inconsistent or unsafe shapes", () => {
    for (const broken of [
      { ...companionTurn, finished: true },
      { ...companionTurn, session_ticket: null },
      { ...companionTurn, audio: null },
      { ...companionTurn, audio_status: "unavailable" },
      { ...companionTurn, audio: { mime_type: "text/html", base64: "SUQz" } },
      { ...companionTurn, audio: { mime_type: "audio/mpeg", base64: "<script>" } },
      { ...companionTurn, entry: "anywhere" },
      { ...companionTurn, next: "grade" },
      { ...companionTurn, turn: 21 },
      { ...companionTurn, library_item_id: "not-a-uuid" },
      { ...companionTurn, reply: " " },
      { ...companionTurn, hints: { ...companionTurn.hints, items: [{ id: "c1" }] } },
    ]) {
      expect(() => parseCompanionTurn(broken)).toThrow(ApiError);
    }
  });
});

function renderAt(path: string, companion: object) {
  const container = { companion } as unknown as AppContainer;
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <ContainerProvider container={container}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/companion" element={<CompanionScreen />} />
          </Routes>
        </MemoryRouter>
      </ContainerProvider>
    </QueryClientProvider>,
  );
}

describe("CompanionScreen", () => {
  it("starts a video conversation with only the entry and selected item", async () => {
    const start = vi.fn().mockResolvedValue(parseCompanionTurn(companionTurn));
    renderAt(`/companion?entry=video&item=${ITEM}`, { start, turn: vi.fn() });
    expect(await screen.findByText("Have you ever had a difficult job?")).toBeInTheDocument();
    expect(start).toHaveBeenCalledWith("video", ITEM);
    expect(screen.getByText("Turn 0 of 20")).toBeInTheDocument();
    expect(screen.getByText(/Practice only/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tap to speak" })).toBeInTheDocument();
  });

  it("shows the Vietnamese line on request and opens hints one level at a time", async () => {
    const user = userEvent.setup();
    renderAt("/companion?entry=home", { start: vi.fn().mockResolvedValue(parseCompanionTurn(companionTurn)),
      turn: vi.fn() });
    await screen.findByText("Have you ever had a difficult job?");
    expect(screen.queryByText(companionTurn.reply_support)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Vietnamese" }));
    expect(screen.getByText(companionTurn.reply_support)).toBeInTheDocument();

    expect(screen.queryByText("Bạn có thể kể về một công việc khó.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Need a hint?" }));
    expect(screen.getByText("Bạn có thể kể về một công việc khó.")).toBeInTheDocument();
    expect(screen.queryByText("difficult")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Another hint" }));
    expect(screen.getByText("difficult")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Another hint" }));
    expect(screen.getByText("Yes, I had a ___ job.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Another hint" }));
    expect(screen.getByText("Yes, I had a difficult job.")).toBeInTheDocument();
    expect(screen.getByText("Now say it in your own words.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Another hint" })).toBeNull();
  });

  it("explains why a conversation cannot start and offers a new one", async () => {
    const start = vi.fn().mockRejectedValue(new ApiError("conflict", 409, { code: "companion_no_items" }));
    renderAt("/companion?entry=review", { start, turn: vi.fn() });
    expect(await screen.findByRole("alert")).toHaveTextContent("Watch and prepare a video first");
    expect(screen.getByRole("button", { name: "Start a new conversation" })).toBeInTheDocument();
  });

  it("refuses an invalid link without calling the backend", () => {
    const start = vi.fn();
    renderAt("/companion?entry=video&item=../../admin", { start, turn: vi.fn() });
    expect(screen.getByRole("alert")).toHaveTextContent("This conversation link is not valid.");
    expect(start).not.toHaveBeenCalled();
  });
});
