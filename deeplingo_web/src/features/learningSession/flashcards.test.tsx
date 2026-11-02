import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import type { ApiClient } from "../../lib/api/apiClient";
import type { VideoLearningSessionStart } from "../../lib/api/dto";
import { WordsApi } from "../words/wordsApi";
import { parseMyWord, type MyWord } from "../words/wordsModels";
import { parseActivityResult } from "../shared/activities/activityModels";
import { parseVideoSessionNext } from "./learningSessionModels";
import { QuickReviewScreen } from "./QuickReviewScreen";

const A = "55555555-5555-5555-5555-555555555555";
const B = "66666666-6666-6666-6666-666666666666";
const empty = () => new ApiError("conflict", 409, { code: "quick_review_empty" });
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const example = { id: uuid(500), text: "We put off the trip.", translation: null, sourceKind: "corpus" as const,
  aiGenerated: false, sourceName: "Sentence collection", licenseName: "CC BY", licenseUrl: null,
  sourceUrl: null, author: "A contributor", startCodepoint: null, endCodepoint: null };

function word(id: string, text: string, addedAt: string, dueAt: string | null = null, extra: object = {}): MyWord {
  return parseMyWord({ concept_id: id, language_code: "en", text, kind: "vocabulary", gloss: `Meaning of ${text}.`,
    list: "saved", saved: true, save_source: "manual", explicit: true, status: "active", added_at: addedAt,
    next_review_at: dueAt, ...extra });
}

function environment(rows = [word(uuid(1), "put off", "2026-10-01", "2000-01-01")]) {
  return {
    onboarding: { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi", is_complete: true })) },
    lists: {
      list: vi.fn(async () => [{ id: A, name: "Travel", languageCode: "en" }, { id: B, name: "Exam", languageCode: "en" }]),
      detail: vi.fn(async (id: string) => ({ id, languageCode: "en", name: id === A ? "Travel" : "Exam",
        words: rows.filter(row => id === A ? row.conceptId !== uuid(3) : row.conceptId === uuid(3)) })),
    },
    words: {
      list: vi.fn(async () => ({ words: rows, summary: null })),
      examples: vi.fn(async () => [example]),
      writeExample: vi.fn(), save: vi.fn(), setStatus: vi.fn(),
    },
    learningSession: {
      startQuickReview: vi.fn<(...args: unknown[]) => Promise<VideoLearningSessionStart>>(async () => { throw empty(); }),
      nextQuickReview: vi.fn<(...args: unknown[]) => Promise<ReturnType<typeof decoded>>>(),
      listQuickReviewSkips: vi.fn(async () => ({ conceptIds: [] as string[], words: [] })),
      attempts: { submitAnswer: vi.fn(async () => ({ outcome: "correct", correct: true, score: 1, feedbackText: "Correct." })) },
    },
  };
}

function mount(c: ReturnType<typeof environment>, path = "/review/quick?mode=familiarize") {
  return render(<MemoryRouter initialEntries={[path]}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ContainerProvider container={c as unknown as AppContainer}><QuickReviewScreen /></ContainerProvider>
    </QueryClientProvider>
  </MemoryRouter>);
}

function decoded(raw: unknown) {
  const state = parseVideoSessionNext(raw, 20);
  return { state, activity: parseActivityResult(state.current_activity) };
}

describe("Familiarize", () => {
  it("flips and reverses word/meaning with a stored example and never writes or starts a session", async () => {
    const c = environment();
    mount(c);
    const card = await screen.findByRole("button", { name: "Flip card" });
    expect(card.querySelector('[aria-hidden="false"]')).toHaveTextContent("put off");
    expect(card.querySelector('[aria-hidden="false"]')).not.toHaveTextContent("Meaning of put off.");
    await userEvent.click(card);
    expect(card.querySelector('[aria-hidden="false"]')).toHaveTextContent("Meaning of put off.");
    expect(await screen.findByText(example.text)).toBeVisible();
    expect(screen.getByText(/CC BY/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Meaning first" }));
    expect(screen.getByRole("button", { name: "Flip card" }).querySelector('[aria-hidden="false"]')).toHaveTextContent("Meaning of put off.");
    await userEvent.click(screen.getByRole("button", { name: "Flip card" }));
    expect(screen.getByRole("button", { name: "Flip card" }).querySelector('[aria-hidden="false"]')).toHaveTextContent("put off");
    expect(c.words.examples).toHaveBeenCalledWith(uuid(1), true);
    expect(c.learningSession.startQuickReview).not.toHaveBeenCalled();
    expect(c.learningSession.attempts.submitAnswer).not.toHaveBeenCalled();
    for (const mutation of [c.words.writeExample, c.words.save, c.words.setStatus]) expect(mutation).not.toHaveBeenCalled();
  });

  it("shows due cards then newest saves, filters eligibility and repeats without a card cap", async () => {
    const rows = [word(uuid(2), "older", "2020-01-01"), word(uuid(3), "newer", "2025-01-01"),
      word(uuid(1), "due", "2019-01-01", "2000-01-01"), word(uuid(4), "paused", "2026-01-01", null, { status: "suspended" }),
      word(uuid(5), "lookup", "2026-01-01", null, { saved: false, explicit: false, save_source: "lookup" }),
      word(uuid(6), "known", "2026-01-01", null, { status: "known", list: "known" }),
      word(uuid(7), "future", "2026-01-01", "2099-01-01"), word(uuid(8), "other language", "2026-01-01", null, { language_code: "zh" }),
      word(uuid(9), "skipped", "2026-01-01")];
    const c = environment(rows);
    c.learningSession.listQuickReviewSkips.mockResolvedValue({ conceptIds: [uuid(9)], words: [] });
    mount(c);
    expect((await screen.findByRole("button", { name: "Flip card" })).querySelector('[aria-hidden="false"]')).toHaveTextContent("due");
    for (const expected of ["newer", "older", "due"]) {
      await userEvent.click(screen.getByRole("button", { name: "Next card" }));
      expect(screen.getByRole("button", { name: "Flip card" }).querySelector('[aria-hidden="false"]')).toHaveTextContent(expected);
    }
    expect(screen.getByRole("progressbar", { name: "Cards viewed" })).toHaveAttribute("max", "3");
    expect(c.learningSession.startQuickReview).not.toHaveBeenCalled();
  });

  it("changes notebooks without showing words from the previous selection", async () => {
    const c = environment([word(uuid(1), "inside A", "2020-01-01"), word(uuid(3), "inside B", "2026-01-01")]);
    mount(c, `/review/quick?mode=familiarize&group_id=${A}`);
    expect((await screen.findByRole("button", { name: "Flip card" })).querySelector('[aria-hidden="false"]')).toHaveTextContent("inside A");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Notebook" }), B);
    await waitFor(() => expect(screen.getByRole("button", { name: "Flip card" }).querySelector('[aria-hidden="false"]')).toHaveTextContent("inside B"));
    expect(c.lists.detail).toHaveBeenCalledWith(B);
    expect(c.learningSession.startQuickReview).not.toHaveBeenCalled();
  });

  it("does not fall back to all words when a notebook read fails", async () => {
    const c = environment();
    c.lists.detail.mockRejectedValue(new ApiError("not_found", 404, { code: "list_not_found" }));
    mount(c, `/review/quick?mode=familiarize&group_id=${A}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("Notebook");
    expect(screen.queryByRole("button", { name: "Flip card" })).not.toBeInTheDocument();
    expect(c.learningSession.startQuickReview).not.toHaveBeenCalled();
  });

  it("requests the existing examples route with read_only and no request body", async () => {
    const client = { get: vi.fn(async () => ({ examples: [] })) };
    await new WordsApi(client as unknown as ApiClient).examples(uuid(1), true);
    expect(client.get).toHaveBeenCalledWith(`/learner/me/words/${uuid(1)}/examples?read_only=true`);
  });

  it("reads recognition dates separately from other FSRS modes on the existing words route", async () => {
    const client = { get: vi.fn(async () => ({ words: [], summary: null })) };
    await new WordsApi(client as unknown as ApiClient).list("en", undefined, true);
    expect(client.get).toHaveBeenCalledWith("/learner/me/words?language_code=en&recognition_only=true");
  });

  it("shows missing meaning/example data without trying to generate or save it", async () => {
    const c = environment([word(uuid(1), "unknown", "2026-01-01", null, { gloss: null })]);
    c.words.examples.mockResolvedValue([]);
    mount(c);
    await userEvent.click(await screen.findByRole("button", { name: "Flip card" }));
    expect(await screen.findByText("No saved example available.")).toBeVisible();
    expect(screen.getByText("Meaning not available.")).toBeVisible();
    expect(c.words.writeExample).not.toHaveBeenCalled();
    expect(c.learningSession.startQuickReview).not.toHaveBeenCalled();
  });
});

describe("Review across batches", () => {
  it("does not repeatedly start when the server returns the same completed batch", async () => {
    const c = environment();
    c.learningSession.startQuickReview.mockResolvedValue({ session_id: uuid(100), session_type: "practice", status: "active",
      created: false, activity_count: 1, next_session_activity_id: uuid(1) });
    c.learningSession.nextQuickReview.mockResolvedValue(decoded({ session_id: uuid(100), status: "completed",
      activity_count: 1, completed_count: 1, current_activity: null }));
    mount(c, "/review/quick");
    expect(await screen.findByRole("alert")).toHaveTextContent("Practice could not start");
    expect(c.learningSession.startQuickReview).toHaveBeenCalledTimes(2);
    expect(c.learningSession.nextQuickReview).toHaveBeenCalledTimes(1);
    expect(c.learningSession.attempts.submitAnswer).not.toHaveBeenCalled();
  });
  it("restarts the selected scope when another tab has abandoned its batch", async () => {
    const c = environment();
    c.learningSession.startQuickReview.mockResolvedValue({ session_id: uuid(100), session_type: "practice", status: "active",
      created: true, activity_count: 1, next_session_activity_id: uuid(1) });
    c.learningSession.nextQuickReview.mockRejectedValue(new ApiError("conflict", 409, { code: "quick_review_scope_changed" }));
    mount(c, `/review/quick?group_id=${A}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("Your review selection changed");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(c.learningSession.startQuickReview).toHaveBeenCalledTimes(2));
    expect(c.learningSession.startQuickReview).toHaveBeenLastCalledWith(A);
    expect(c.learningSession.attempts.submitAnswer).not.toHaveBeenCalled();
  });
  it("grades 22 answers on the server across two batches and stops only when no cards remain", async () => {
    const c = environment();
    let answered = 0;
    const start = (n: number) => ({ session_id: uuid(100 + n), session_type: "practice" as const, status: "active",
      created: true, activity_count: n === 1 ? 20 : 2, next_session_activity_id: uuid(1) });
    c.learningSession.startQuickReview.mockResolvedValueOnce(start(1)).mockResolvedValueOnce(start(2)).mockRejectedValue(empty());
    c.learningSession.nextQuickReview.mockImplementation(async (sessionId) => {
      const count = sessionId === uuid(101) ? 20 : 2;
      const completed = sessionId === uuid(101) ? Math.min(answered, 20) : answered - 20;
      return decoded({ session_id: sessionId, status: completed === count ? "completed" : "active", activity_count: count,
        completed_count: completed, current_activity: completed === count ? null : {
          status: "ready", metadata: {}, activity: { session_activity_id: uuid(answered + 1), activity_type: "mcq",
            language_code: "en", learning_object_id: null, execution: {
              question: `Card ${answered + 1}`, options: ["The meaning", "Other", "Another", "Không nhớ"] } } } });
    });
    c.learningSession.attempts.submitAnswer.mockImplementation(async () => {
      answered += 1;
      return { outcome: "correct", correct: true, score: 1, feedbackText: "Correct." };
    });
    mount(c, `/review/quick?group_id=${A}`);
    for (let index = 0; index < 22; index += 1) {
      await userEvent.click(await screen.findByRole("radio", { name: "The meaning" }));
      await userEvent.click(screen.getByRole("button", { name: "Check" }));
      await userEvent.click(await screen.findByRole("button", { name: "Continue" }));
    }
    expect(await screen.findByText("Quick review done")).toBeVisible();
    expect(screen.getByText("22 cards completed")).toBeVisible();
    expect(c.learningSession.startQuickReview).toHaveBeenCalledTimes(3);
    expect(c.learningSession.startQuickReview.mock.calls.every(call => call[0] === A)).toBe(true);
    expect(c.learningSession.attempts.submitAnswer).toHaveBeenCalledTimes(22);
    for (const call of c.learningSession.attempts.submitAnswer.mock.calls as unknown[][]) {
      expect(call[1]).toEqual({ selected_option: 0 });
      expect(JSON.stringify(call)).not.toMatch(/rating|correct|score|due/);
    }
  }, 15000);
});
