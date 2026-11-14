import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { startPcmRecorder } from "../../lib/audio/pcmRecorder";
import { GrammarShelf } from "../words/GrammarShelf";
import { ReviewDecks } from "./ReviewDecks";
import { ReviewSessionScreen } from "./ReviewSessionScreen";
import { parseAnswer, parseDecks, parseDue, parseExercise, type AnswerResult, type DueCards, type ReviewCard } from "./reviewModels";

const hanzi = vi.hoisted(() => ({ create: vi.fn() }));
vi.mock("hanzi-writer", () => ({ default: { create: hanzi.create } }));
vi.mock("../../lib/audio/pcmRecorder", async (original) => ({
  ...(await original<typeof import("../../lib/audio/pcmRecorder")>()),
  startPcmRecorder: vi.fn(),
}));

const card = (id: string, exercise: ReviewCard["exercise"], text = "leave"): ReviewCard => ({ conceptId: id, text, reading: null, isNew: false, exercise });
const EVERY_TYPE: ReviewCard[] = [
  card("c1", { type: "flashcard", text: "leave", reading: null, meaning: "rời đi", sentence: null }),
  card("c2", { type: "choice", text: "table", reading: null, sentence: null, options: ["cái bàn", "dòng sông", "ăn uống"] }, "table"),
  card("c3", { type: "listening", options: ["apple", "river", "garden", "window"] }, "river"),
  card("c4", { type: "cloze", sentence: "I have to ____ now.", meaning: "rời đi", source: { text: "I have to ____ now.", origin: "video", libraryItemId: null, startMs: null } }),
  card("c5", { type: "writing", script: "letters", length: 5, meaning: "quyển sách" }, "book"),
  card("c6", { type: "pronunciation", text: "garden", reading: null, meaning: "khu vườn" }, "garden"),
];

function result(conceptId: string, correct = true, expected = "x"): AnswerResult {
  return { conceptId, correct, outcome: correct ? "correct" : "incorrect", grade: correct ? "good" : "again", scheduled: true,
    nextReviewAt: "2026-11-20T00:00:00Z", expected, duplicate: false };
}

function fakeReview(cards: ReviewCard[], language = "en") {
  const due: DueCards = { languageCode: language, dueCount: cards.length, newCount: 0, cards };
  return {
    due: vi.fn(async () => due),
    answer: vi.fn(async (request: { conceptId: string }) => result(request.conceptId)),
    answerPronunciation: vi.fn(async (request: { conceptId: string }) => result(request.conceptId)),
    audioUrl: vi.fn(async () => "blob:audio"),
    decks: vi.fn(async () => [{ languageCode: "en", dueCount: 3, newCount: 2, totalCount: 9 }, { languageCode: "zh", dueCount: 1, newCount: 0, totalCount: 4 }]),
  };
}

function mount(container: object, ui: React.ReactNode, entry = "/review/en?mode=mixed", path = "/review/:language") {
  return render(<MemoryRouter initialEntries={[entry]}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ContainerProvider container={container as unknown as AppContainer}>
        <Routes><Route path={path} element={ui} /><Route path="*" element={<output>elsewhere</output>} /></Routes>
      </ContainerProvider>
    </QueryClientProvider>
  </MemoryRouter>);
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:x");
  window.HTMLMediaElement.prototype.play = vi.fn(async () => undefined);
  window.HTMLMediaElement.prototype.pause = vi.fn();
});

describe("review models", () => {
  it("parses every exercise type and rejects a malformed one", () => {
    for (const item of EVERY_TYPE) expect(parseExercise({ type: item.exercise.type, prompt: wire(item.exercise) }).type).toBe(item.exercise.type);
    expect(() => parseExercise({ type: "choice", prompt: { text: "a", options: ["same", "same"] } })).toThrow();
    expect(() => parseExercise({ type: "guess", prompt: {} })).toThrow();
    expect(() => parseDue({ language_code: "en", due_count: 1, new_count: 0, cards: [{ concept_id: "c", text: "t", is_new: "no" }] })).toThrow();
    expect(parseDecks({ decks: [{ language_code: "zh", due_count: 2, new_count: 1, total_count: 5 }] })[0].dueCount).toBe(2);
    expect(() => parseAnswer({ concept_id: "other", correct: true, scheduled: true, expected: "", duplicate: false }, "c1")).toThrow();
  });
});

describe("one review session for every exercise type", () => {
  it("runs flashcard, choice, listening, cloze, writing and pronunciation in one pass", async () => {
    const mic = { takeChunk: vi.fn(), stop: vi.fn(() => new Int16Array(16_000)), dispose: vi.fn() };
    vi.mocked(startPcmRecorder).mockResolvedValue(mic);
    const review = fakeReview(EVERY_TYPE);
    mount({ review }, <ReviewSessionScreen />);
    const user = userEvent.setup();
    const next = async () => user.click(await screen.findByRole("button", { name: "Next" }));

    await user.click(await screen.findByRole("button", { name: "Show the answer" }));
    await user.click(screen.getByRole("button", { name: "Good" }));
    await next();
    await user.click(await screen.findByRole("button", { name: "cái bàn" }));
    await next();
    await user.click(await screen.findByRole("button", { name: "Listen" }));
    await user.click(screen.getByRole("button", { name: "river" }));
    await next();
    await user.type(await screen.findByRole("textbox", { name: "Your answer" }), "leave");
    await user.click(screen.getByRole("button", { name: "Check" }));
    await next();
    await user.click(await screen.findByRole("button", { name: "Hint" }));
    await user.type(screen.getByRole("textbox", { name: "Your answer" }), "book");
    await user.click(screen.getByRole("checkbox", { name: "Ignore accents" }));
    await user.click(screen.getByRole("button", { name: "Check" }));
    await next();
    await user.click(await screen.findByRole("button", { name: "Start recording" }));
    await user.click(await screen.findByRole("button", { name: "Stop recording" }));
    await next();

    expect(await screen.findByText("Review complete")).toBeInTheDocument();
    expect(screen.getByText("6 of 6 right")).toBeInTheDocument();
    const calls = review.answer.mock.calls.map(([request]) => request as unknown as Record<string, unknown>);
    expect(calls.map((call) => call.exerciseType)).toEqual(["flashcard", "choice", "listening", "cloze", "writing"]);
    expect(calls.map((call) => call.answer)).toEqual([{ rating: "good" }, { option: "cái bàn" }, { option: "river" }, { text: "leave" },
      { text: "book", ignore_accents: true }]);
    expect(calls[4].hintUsed).toBe(true);
    expect(new Set(calls.map((call) => call.passId)).size).toBe(1);
    expect(new Set(calls.map((call) => call.clientEventId)).size).toBe(5);
    expect(review.answerPronunciation).toHaveBeenCalledWith(expect.objectContaining({ conceptId: "c6", passId: calls[0].passId }), expect.any(Blob));
    expect(review.audioUrl).toHaveBeenCalledWith("c3");
    expect(review.due).toHaveBeenCalledWith("en", "mixed", []);
  });

  it("writes Han characters stroke by stroke and sends the characters with the mistakes", async () => {
    let quiz: { onComplete: (summary: { totalMistakes: number }) => void } | null = null;
    hanzi.create.mockImplementation(() => ({
      quiz: vi.fn((options) => { quiz = options; return Promise.resolve(); }), cancelQuiz: vi.fn(), animateCharacter: vi.fn(),
    }));
    const review = fakeReview([card("z1", { type: "writing", script: "strokes", characters: "你好", reading: "nǐ hǎo", meaning: "xin chào" }, "你好")], "zh");
    mount({ review }, <ReviewSessionScreen />, "/review/zh?mode=writing&concepts=z1");
    await waitFor(() => expect(quiz).not.toBeNull());
    act(() => quiz!.onComplete({ totalMistakes: 1 }));
    await waitFor(() => expect(hanzi.create).toHaveBeenCalledWith(expect.anything(), "好", expect.anything()));
    act(() => quiz!.onComplete({ totalMistakes: 2 }));
    await waitFor(() => expect(review.answer).toHaveBeenCalled());
    expect(review.answer.mock.calls[0][0]).toMatchObject({ exerciseType: "writing", answer: { text: "你好", mistakes: 3 }, languageCode: "zh" });
    expect(review.due).toHaveBeenCalledWith("zh", "writing", ["z1"]);
  });

  it("sends a lost answer again with the same event id", async () => {
    const review = fakeReview([EVERY_TYPE[1]]);
    review.answer.mockRejectedValueOnce(new Error("network"));
    mount({ review }, <ReviewSessionScreen />);
    await userEvent.click(await screen.findByRole("button", { name: "cái bàn" }));
    await userEvent.click(await screen.findByRole("button", { name: "Send again" }));
    expect(await screen.findByText("Correct")).toBeInTheDocument();
    const [first, second] = review.answer.mock.calls.map(([request]) => (request as unknown as { clientEventId: string }).clientEventId);
    expect(first).toBe(second);
  });

  it("shows the right answer after a wrong one and an empty deck plainly", async () => {
    const review = fakeReview([EVERY_TYPE[1]]);
    review.answer.mockResolvedValueOnce(result("c2", false, "cái bàn"));
    const view = mount({ review }, <ReviewSessionScreen />);
    await userEvent.click(await screen.findByRole("button", { name: "dòng sông" }));
    expect(await screen.findByText("Not quite")).toBeInTheDocument();
    expect(screen.getByText("Answer: cái bàn")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "cái bàn" })).toHaveAttribute("data-result", "correct");
    view.unmount();
    mount({ review: fakeReview([]) }, <ReviewSessionScreen />);
    expect(await screen.findByText("Nothing to review in this deck right now.")).toBeInTheDocument();
  });
});

describe("decks and grammar in the notebook", () => {
  it("shows one deck per language with what is due", async () => {
    mount({ review: fakeReview([]) }, <ReviewDecks />, "/words/lists", "/words/lists");
    const deck = await screen.findByRole("link", { name: "Review 中文: 1 due, 0 new" });
    expect(deck).toHaveAttribute("href", "/review/zh");
    expect(screen.getByRole("link", { name: "Review English: 3 due, 2 new" })).toHaveAttribute("href", "/review/en");
  });

  it("lists the agent's redo requests and closes one with a correct answer", async () => {
    const exercise = { id: "en.a1.be.1", grammarKey: "en.a1.be", prompt: "She ___ a teacher.", options: [{ id: "a", text: "is" }, { id: "b", text: "are" }] };
    const review = {
      grammar: vi.fn(async () => ({ languageCode: "en", levels: ["A1"], level: "A1", topics: [{ key: "t", title: "Verbs" }],
        points: [{ key: "en.a1.be", title: "To be", topicKey: "t", lesson: null, exerciseCount: 1, attempts: 0, correctCount: 0, incorrectCount: 0, lessonLearnedAt: null }],
        redo: [{ requestId: "r1", grammarKey: "en.a1.be", title: "To be", level: "A1", reason: "Said “she are”" }] })),
      grammarExercises: vi.fn(async () => [exercise]),
      grammarAnswer: vi.fn(async () => ({ exerciseId: exercise.id, correct: true, correctOptionId: "a", explanation: "She is.", redoClosed: 1 })),
    };
    mount({ review }, <GrammarShelf toggle={null} language="en" />, "/words/lists", "/words/lists");
    const redo = await screen.findByRole("region", { name: "To redo" });
    expect(within(redo).getByText("Said “she are”")).toBeInTheDocument();
    await userEvent.click(within(redo).getByRole("button", { name: "Redo" }));
    expect(review.grammarExercises).toHaveBeenCalledWith("en", { grammarKey: "en.a1.be" });
    await userEvent.click(await screen.findByRole("radio", { name: "is" }));
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText("Removed from your redo list.")).toBeInTheDocument();
    expect(review.grammarAnswer).toHaveBeenCalledWith("en", exercise, "a", expect.any(String));
  });
});

function wire(exercise: ReviewCard["exercise"]): Record<string, unknown> {
  switch (exercise.type) {
    case "cloze": return { sentence: exercise.sentence, meaning: exercise.meaning, source: { text: exercise.source.text, origin: exercise.source.origin } };
    case "flashcard": return { text: exercise.text, reading: exercise.reading, meaning: exercise.meaning, sentence: null };
    default: return { ...exercise };
  }
}
