import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import {
  addReports,
  emptyReport,
  parseImportReport,
  parseListDetail,
  parseListSummaries,
  splitIntoBatches,
  type ImportReport,
  type ListDetail,
} from "./listsModels";
import { WordListScreen } from "./WordListScreen";
import { WordListsScreen } from "./WordListsScreen";

const LIST = "55555555-5555-5555-5555-555555555555";
const ENTRY = "66666666-6666-6666-6666-666666666666";

const rawSummary = { id: LIST, language_code: "en", name: "Travel", description: null, word_count: 1, waiting_count: 2 };
const rawDetail = {
  ...rawSummary,
  words: [{ concept_id: "c1", text: "airport", gloss: "A place for planes.", status: "backlog", rung: 0, level_label: "A2", above_level: false }],
  waiting: [
    { id: "l1", text: "bank", gloss: null, resolution: "ambiguous", candidates: [
      { entry_id: ENTRY, sense_id: "s1", headword: "bank", text: "Where money is kept.", part_of_speech: "noun" },
      { entry_id: ENTRY, sense_id: "s2", headword: "bank", text: "A river side.", part_of_speech: "noun" },
    ] },
    { id: "l2", text: "zzz", gloss: null, resolution: "unresolved", candidates: [] },
  ],
};
const rawReport = { matched: 1, ambiguous: 0, unresolved: 0, already_in_list: 0, duplicates: 0, too_long: 0, over_limit: 0, above_level: 0, list_full: false };

function report(overrides: Partial<ImportReport> = {}): ImportReport {
  return { ...parseImportReport(rawReport), ...overrides };
}

function mount(ui: React.ReactNode, container: unknown, path: string, route: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <QueryClientProvider client={queryClient}>
        <ContainerProvider container={container as AppContainer}>
          <Routes>
            <Route path={route} element={ui} />
            <Route path="/words/lists/:listId" element={<p>list page</p>} />
          </Routes>
        </ContainerProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("word list models", () => {
  it("parses summaries and details and rejects a bad resolution", () => {
    expect(parseListSummaries([rawSummary])[0]).toMatchObject({ name: "Travel", wordCount: 1, waitingCount: 2 });
    const detail = parseListDetail(rawDetail);
    expect(detail.waiting[0].candidates).toHaveLength(2);
    expect(detail.words[0]).toMatchObject({ text: "airport", status: "backlog", levelLabel: "A2" });
    expect(() => parseListDetail({ ...rawDetail, waiting: [{ ...rawDetail.waiting[1], resolution: "maybe" }] })).toThrow(ApiError);
    expect(() => parseImportReport({ ...rawReport, list_full: "no" })).toThrow(ApiError);
  });

  it("splits a paste into batches of at most fifty non-empty lines", () => {
    const text = Array.from({ length: 120 }, (_, n) => (n % 10 === 0 ? "" : `word${n}`)).join("\r\n");
    const batches = splitIntoBatches(text);
    expect(batches.map((batch) => batch.split("\n").length)).toEqual([50, 50, 8]);
    expect(splitIntoBatches("  \n\n")).toEqual([]);
  });

  it("adds reports together", () => {
    const sum = addReports(report({ matched: 2 }), report({ matched: 3, listFull: true }));
    expect(sum).toMatchObject({ matched: 5, listFull: true });
    expect(emptyReport().matched).toBe(0);
  });
});

describe("My lists screen", () => {
  function container(overrides: Record<string, unknown> = {}) {
    return {
      onboarding: { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) },
      lists: {
        list: vi.fn(async () => parseListSummaries([rawSummary])),
        create: vi.fn(async () => parseListSummaries([rawSummary])[0]),
        ...overrides,
      },
    };
  }

  it("shows the lists and creates one in the learning language, then opens it", async () => {
    const c = container();
    mount(<WordListsScreen />, c, "/words/lists", "/words/lists");
    expect(await screen.findByText("Travel")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "English" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Notebooks" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Grammar" })).toHaveAttribute("href", "/review/quick?mode=grammar");
    await userEvent.click(screen.getByRole("button", { name: "New notebook" }));
    await userEvent.type(screen.getByLabelText("Notebook name"), "  IELTS ");
    await userEvent.click(screen.getByRole("button", { name: "Create notebook" }));
    await waitFor(() => expect(c.lists.create).toHaveBeenCalledWith("en", "IELTS"));
    expect(await screen.findByText("list page")).toBeInTheDocument();
  });

  it("explains a name that is already taken", async () => {
    const taken = new ApiError("conflict", 409, { code: "list_name_taken" });
    const c = container({ create: vi.fn(async () => { throw taken; }) });
    mount(<WordListsScreen />, c, "/words/lists", "/words/lists");
    await userEvent.click(await screen.findByRole("button", { name: "New notebook" }));
    await userEvent.type(await screen.findByLabelText("Notebook name"), "Travel");
    await userEvent.click(screen.getByRole("button", { name: "Create notebook" }));
    expect(await screen.findByText("You already have a notebook with that name.")).toBeInTheDocument();
  });
});

describe("One list screen", () => {
  function container(overrides: Record<string, unknown> = {}) {
    const detail: ListDetail = parseListDetail(rawDetail);
    return {
      lists: {
        detail: vi.fn(async () => detail),
        importBatch: vi.fn<(listId: string, text: string) => Promise<ImportReport>>(async () => report()),
        chooseMeaning: vi.fn(async () => detail.words[0]),
        dismissLine: vi.fn(async () => undefined),
        removeWord: vi.fn(async () => undefined),
        remove: vi.fn(async () => undefined),
        ...overrides,
      },
    };
  }
  const open = (c: unknown) => mount(<WordListScreen />, c, `/words/lists/${LIST}`, "/words/lists/:listId");

  it("shows the words and the lines waiting for the learner", async () => {
    open(container());
    expect(await screen.findByText("airport")).toBeInTheDocument();
    expect(screen.getByText("Waiting for you · 2")).toBeInTheDocument();
    expect(screen.getByText("Where money is kept.")).toBeInTheDocument();
    expect(screen.getByText(/Not found in the dictionary/)).toBeInTheDocument();
    // Quizlet-style study modes sit at the top of the notebook.
    const modes = screen.getByRole("navigation", { name: "Study modes" });
    expect(within(modes).getByRole("link", { name: /Flashcards/ })).toHaveAttribute("href", `/review/quick?mode=familiarize&group_id=${LIST}`);
    expect(within(modes).getByRole("link", { name: /Learn/ })).toHaveAttribute("href", `/review/quick?mode=review&group_id=${LIST}`);
    expect(within(modes).getByRole("link", { name: /Fill in the blank/ })).toHaveAttribute("href", `/review/quick?mode=review&question_type=cloze&group_id=${LIST}`);
    expect(within(modes).queryByRole("link", { name: /Grammar/ })).not.toBeInTheDocument();
  });

  it("sends a long paste in batches of at most fifty lines and reports the total", async () => {
    const c = container();
    open(c);
    const paste = Array.from({ length: 120 }, (_, n) => `word${n}`).join("\n");
    await userEvent.click(await screen.findByRole("button", { name: "Add" }));
    await userEvent.click(await screen.findByLabelText("Paste words, one per line"));
    await userEvent.paste(paste);
    await userEvent.click(screen.getByRole("button", { name: "Add words" }));
    await waitFor(() => expect(c.lists.importBatch).toHaveBeenCalledTimes(3));
    expect(c.lists.importBatch.mock.calls.map((call) => (call[1] as string).split("\n").length)).toEqual([50, 50, 20]);
    expect(c.lists.importBatch.mock.calls.every((call) => call[0] === LIST)).toBe(true);
    expect(await screen.findByText("3 added")).toBeInTheDocument();
  });

  it("stops at the first failed batch and says it is safe to try again", async () => {
    const importBatch = vi.fn()
      .mockResolvedValueOnce(report())
      .mockRejectedValueOnce(new ApiError("network", null, {}))
      .mockResolvedValue(report());
    open(container({ importBatch }));
    await userEvent.click(await screen.findByRole("button", { name: "Add" }));
    await userEvent.click(await screen.findByLabelText("Paste words, one per line"));
    await userEvent.paste(Array.from({ length: 120 }, (_, n) => `word${n}`).join("\n"));
    await userEvent.click(screen.getByRole("button", { name: "Add words" }));
    expect(await screen.findByText(/Batch 2 of 3 could not be sent/)).toBeInTheDocument();
    expect(importBatch).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Paste words, one per line")).toHaveValue(Array.from({ length: 120 }, (_, n) => `word${n}`).join("\n"));
  });

  it("stops when the list is full", async () => {
    const importBatch = vi.fn(async () => report({ listFull: true }));
    open(container({ importBatch }));
    await userEvent.click(await screen.findByRole("button", { name: "Add" }));
    await userEvent.click(await screen.findByLabelText("Paste words, one per line"));
    await userEvent.paste(Array.from({ length: 120 }, (_, n) => `word${n}`).join("\n"));
    await userEvent.click(screen.getByRole("button", { name: "Add words" }));
    expect(await screen.findByText("The notebook is full. Remove a word to add more.")).toBeInTheDocument();
    expect(importBatch).toHaveBeenCalledTimes(1);
  });

  it("sends only a stored candidate when the learner picks a meaning, and can dismiss a line", async () => {
    const c = container();
    open(c);
    await userEvent.click(await screen.findByRole("button", { name: "Use this meaning for bank: A river side." }));
    await waitFor(() => expect(c.lists.chooseMeaning).toHaveBeenCalledWith(LIST, "l1", ENTRY, "s2"));
    await userEvent.click(screen.getByRole("button", { name: "Dismiss zzz" }));
    await waitFor(() => expect(c.lists.dismissLine).toHaveBeenCalledWith(LIST, "l2"));
  });

  it("removes a word from the list only", async () => {
    const c = container();
    open(c);
    await userEvent.click(await screen.findByRole("button", { name: "Remove airport from this notebook" }));
    await waitFor(() => expect(c.lists.removeWord).toHaveBeenCalledWith(LIST, "c1"));
  });

  it("filters the words by what the learner can use", async () => {
    const detail = parseListDetail({ ...rawDetail, words: [rawDetail.words[0], { ...rawDetail.words[0], concept_id: "c2", text: "rely on", rung: 3 }] });
    open(container({ detail: vi.fn(async () => detail) }));
    await userEvent.click(await screen.findByRole("tab", { name: "Can use · 1" }));
    expect(screen.getByText("rely on")).toBeInTheDocument();
    expect(screen.queryByText("airport")).not.toBeInTheDocument();
  });

  it("says when the list is not found", async () => {
    const detail = vi.fn(async () => { throw new ApiError("not_found", 404, { code: "list_not_found" }); });
    open(container({ detail }));
    expect(await screen.findByText("This notebook was not found.")).toBeInTheDocument();
  });
});
