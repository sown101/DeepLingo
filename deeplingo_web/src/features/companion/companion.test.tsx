import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { CompanionMemoryScreen } from "./CompanionMemoryScreen";
import { CompanionScreen } from "./CompanionScreen";
import { parseCompanionMemory, parseCompanionTurn } from "./companionModels";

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

const lookedUpFarm = {
  word: "farm",
  headword: "farm",
  senses: [{ text: "A place where crops are grown or animals are raised.", part_of_speech: "noun" }],
  source_name: "Wiktionary",
  source_license: "CC BY-SA 4.0",
  source_url: "https://en.wiktionary.org/wiki/farm",
};

describe("companion turn parsing", () => {
  it("accepts the backend shape", () => {
    const turn = parseCompanionTurn(companionTurn);
    expect(turn.hints.items[0].text).toBe("difficult");
    expect(turn.audio?.mime_type).toBe("audio/mpeg");
  });

  it("accepts looked-up dictionary words and treats a missing field as none (ADR-021 G2)", () => {
    expect(parseCompanionTurn(companionTurn).looked_up).toEqual([]);
    const turn = parseCompanionTurn({ ...companionTurn, looked_up: [lookedUpFarm] });
    expect(turn.looked_up[0].senses[0].part_of_speech).toBe("noun");
    for (const broken of [
      { ...lookedUpFarm, senses: [] },
      { ...lookedUpFarm, source_url: "javascript:alert(1)" },
      { ...lookedUpFarm, headword: " " },
    ]) {
      expect(() => parseCompanionTurn({ ...companionTurn, looked_up: [broken] })).toThrow(ApiError);
    }
  });

  it("accepts a finished turn without ticket and a text-only turn", () => {
    const finished = parseCompanionTurn({ ...companionTurn, finished: true, session_ticket: null, expires_at: null,
      audio: null, audio_status: "unavailable" });
    expect(finished.finished).toBe(true);
    expect(finished.audio).toBeNull();
  });

  it("accepts a practice suggestion and treats a missing one as none (M1 S3)", () => {
    expect(parseCompanionTurn(companionTurn).practice_suggestion).toBeNull();
    const suggestion = { tool: "dictation", segment_id: ITEM, start_ms: 8000, end_ms: 12000, reason: "Nghe lại câu này." };
    expect(parseCompanionTurn({ ...companionTurn, practice_suggestion: suggestion }).practice_suggestion).toEqual(suggestion);
    for (const broken of [
      { ...suggestion, tool: "questions" },
      { ...suggestion, segment_id: "s2" },
      { ...suggestion, end_ms: 8000 },
      { ...suggestion, reason: " " },
    ]) {
      expect(() => parseCompanionTurn({ ...companionTurn, practice_suggestion: broken })).toThrow(ApiError);
    }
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
            <Route path="/companion/memory" element={<CompanionMemoryScreen />} />
            <Route path="/home" element={<p>Home screen</p>} />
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

  it("shows a looked-up word with its dictionary source", async () => {
    const start = vi.fn().mockResolvedValue(parseCompanionTurn({ ...companionTurn, looked_up: [lookedUpFarm] }));
    renderAt(`/companion?entry=video&item=${ITEM}`, { start, turn: vi.fn() });
    expect(await screen.findByLabelText("Dictionary: farm")).toBeInTheDocument();
    expect(screen.getByText("A place where crops are grown or animals are raised.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Wiktionary" })).toHaveAttribute("href", "https://en.wiktionary.org/wiki/farm");
    expect(screen.getByText(/CC BY-SA 4.0/)).toBeInTheDocument();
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

describe("companion memory (ADR-018 phase 2)", () => {
  const note = {
    id: "22222222-2222-2222-2222-222222222222",
    language_code: "en",
    kind: "recurring_error",
    text: "Quên thì quá khứ",
    example_quote: "I work in farm",
    usage_count: 1,
    updated_at: "2026-10-12T10:00:00Z",
  };

  it("parses memory and refuses notes without consent", () => {
    expect(parseCompanionMemory({ status: "on", notes: [note] }).notes[0].kind).toBe("recurring_error");
    expect(parseCompanionTurn({ ...companionTurn, memory_status: "ask" }).memory_status).toBe("ask");
    expect(parseCompanionTurn(companionTurn).memory_status).toBe("off");
    for (const broken of [
      { status: "off", notes: [note] },
      { status: "maybe", notes: [] },
      { status: "on", notes: [{ ...note, kind: "password" }] },
      { status: "on", notes: [{ ...note, id: "../x" }] },
    ]) {
      expect(() => parseCompanionMemory(broken)).toThrow(ApiError);
    }
  });

  it("asks for consent on the first conversation and saves the choice", async () => {
    const user = userEvent.setup();
    const setMemoryEnabled = vi.fn().mockResolvedValue({ status: "on", notes: [] });
    renderAt("/companion?entry=home", {
      start: vi.fn().mockResolvedValue(parseCompanionTurn({ ...companionTurn, memory_status: "ask" })),
      turn: vi.fn(), finish: vi.fn(), setMemoryEnabled,
    });
    expect(await screen.findByText("Cho phép bạn đồng hành ghi nhớ?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cho phép" }));
    expect(setMemoryEnabled).toHaveBeenCalledWith(true);
    expect(screen.queryByText("Cho phép bạn đồng hành ghi nhớ?")).toBeNull();
  });

  it("does not ask again once memory is decided", async () => {
    renderAt("/companion?entry=home", {
      start: vi.fn().mockResolvedValue(parseCompanionTurn({ ...companionTurn, memory_status: "on" })),
      turn: vi.fn(), finish: vi.fn(),
    });
    await screen.findByText("Have you ever had a difficult job?");
    expect(screen.queryByText("Cho phép bạn đồng hành ghi nhớ?")).toBeNull();
  });

  it("leaving before speaking does not finish a session on the server", async () => {
    const user = userEvent.setup();
    const finish = vi.fn().mockResolvedValue(undefined);
    renderAt("/companion?entry=home", {
      start: vi.fn().mockResolvedValue(parseCompanionTurn(companionTurn)), turn: vi.fn(), finish,
    });
    await screen.findByText("Have you ever had a difficult job?");
    await user.click(screen.getByRole("button", { name: "Leave" }));
    expect(await screen.findByText("Home screen")).toBeInTheDocument();
    expect(finish).not.toHaveBeenCalled();
  });

  it("lists notes and lets the learner delete one, delete all or turn memory off", async () => {
    const user = userEvent.setup();
    const companion = {
      getMemory: vi.fn().mockResolvedValue(parseCompanionMemory({ status: "on", notes: [note] })),
      deleteMemoryNote: vi.fn().mockResolvedValue(undefined),
      deleteAllMemory: vi.fn().mockResolvedValue(undefined),
      setMemoryEnabled: vi.fn().mockResolvedValue({ status: "off", notes: [] }),
    };
    renderAt("/companion/memory", companion);
    expect(await screen.findByText("Quên thì quá khứ")).toBeInTheDocument();
    expect(screen.getByText("Lỗi hay gặp · en")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete note: Quên thì quá khứ" }));
    expect(companion.deleteMemoryNote).toHaveBeenCalledWith(note.id);
    await user.click(screen.getByRole("button", { name: "Delete all notes" }));
    expect(companion.deleteAllMemory).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Turn off and delete everything" }));
    expect(companion.setMemoryEnabled).toHaveBeenCalledWith(false);
    expect(await screen.findByText("off")).toBeInTheDocument();
  });

  it("lets the learner correct a note and shows how often it was noticed (ADR-021 G3)", async () => {
    const user = userEvent.setup();
    const repeated = { ...note, usage_count: 3 };
    const companion = {
      getMemory: vi.fn().mockResolvedValue(parseCompanionMemory({ status: "on", notes: [repeated] })),
      editMemoryNote: vi.fn().mockResolvedValue(undefined),
      deleteMemoryNote: vi.fn(), deleteAllMemory: vi.fn(), setMemoryEnabled: vi.fn(),
    };
    renderAt("/companion/memory", companion);
    expect(await screen.findByText("Noticed 3 times")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit note: Quên thì quá khứ" }));
    const field = screen.getByRole("textbox", { name: "Note text" });
    await user.clear(field);
    await user.type(field, "Hay quên thì quá khứ");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(companion.editMemoryNote).toHaveBeenCalledWith(note.id, "Hay quên thì quá khứ");
  });

  it("shows which notes the companion read for this conversation", async () => {
    const start = vi.fn().mockResolvedValue(parseCompanionTurn({
      ...companionTurn, memory_status: "on",
      memory_used: [{ id: note.id, kind: "recurring_error", text: "Quên thì quá khứ" }],
    }));
    renderAt(`/companion?entry=video&item=${ITEM}`, { start, turn: vi.fn() });
    expect(await screen.findByText("Bạn đồng hành đang nhớ 1 điều về bạn")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Xem hoặc sửa ghi nhớ" })).toHaveAttribute("href", "/companion/memory");
    expect(() => parseCompanionTurn({ ...companionTurn, memory_used: [{ id: "x", kind: "interest", text: "a" }] }))
      .toThrow(ApiError);
  });

  it("shows an undecided learner the choice instead of 'off'", async () => {
    const user = userEvent.setup();
    const setMemoryEnabled = vi.fn().mockResolvedValue({ status: "on", notes: [] });
    renderAt("/companion/memory", {
      getMemory: vi.fn().mockResolvedValue({ status: "ask", notes: [] }), setMemoryEnabled,
    });
    expect(await screen.findByText("You have not decided yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Allow memory" }));
    expect(setMemoryEnabled).toHaveBeenCalledWith(true);
  });
});
