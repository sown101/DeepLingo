import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { MyWord } from "../words/wordsModels";
import { ProgressApi } from "./progressApi";
import { LearningProgressScreen } from "./LearningProgressScreen";
import { parseSpeakingHistory, wordProgress, type SpeakingHistoryPage } from "./learningProgressModels";

const ID = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const ITEM = ID(1), WORD = ID(2), NOW = "2026-10-27T10:00:00Z";
function word(rung = 0, changes: Partial<MyWord> = {}): MyWord {
  return { conceptId: WORD, text: "share", languageCode: "en", kind: "vocabulary", gloss: "to share", list: "saved", saved: true,
    saveSource: "occurrence", addedAt: NOW, nextReviewAt: null, status: "backlog", explicit: true, priority: 40, levelLabel: null, rung, aboveLevel: false, ...changes };
}
function rawSession(n = 3, changes = {}) {
  return { session_id: ID(n), language_code: "en", library_item_id: ITEM, occurred_at: NOW, status: "completed",
    targets: [{ concept_id: WORD, text: "share" }], events: [{ concept_id: WORD, text: "share", kind: "framed_use" }], ...changes };
}
function page(sessions = [rawSession()], next: string | null = null) { return { sessions, next_cursor: next }; }

const clients: QueryClient[] = [];
function mount(options: { words?: MyWord[]; history?: (language: "en" | "zh", video?: string, cursor?: string) => Promise<SpeakingHistoryPage>;
  list?: () => Promise<{ words: MyWord[]; summary: null }>; path?: string; profileFail?: boolean; videosFail?: boolean } = {}) {
  const load = vi.fn(options.history ?? (async () => parseSpeakingHistory(page())));
  const list = vi.fn(async (_language: string) => options.list ? options.list() : ({ words: options.words ?? [word()], summary: null }));
  const writes = vi.fn();
  const container = { onboarding: { loadProfile: vi.fn(async () => { if (options.profileFail) throw Error("offline"); return { learning_language: "en", support_language: "vi" }; }) },
    words: { list, save: writes, setStatus: writes, activateToday: writes }, progress: { loadSpeakingHistory: load },
    library: { listVideos: vi.fn(async () => { if (options.videosFail) throw Error("offline"); return [
      { library_item_id: ITEM, title: "A real video", language_code: "en" }, { library_item_id: ID(9), title: "中文视频", language_code: "zh" }]; }) },
  } as unknown as AppContainer;
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } }); clients.push(query);
  render(<MemoryRouter initialEntries={[options.path ?? "/learning-progress"]}><QueryClientProvider client={query}>
    <ContainerProvider container={container}><LearningProgressScreen /></ContainerProvider>
  </QueryClientProvider></MemoryRouter>);
  return { load, list, writes, query };
}
afterEach(() => { cleanup(); clients.splice(0).forEach(client => client.clear()); });

describe("L4 speaking history decoder", () => {
  it("accepts only derived metadata and preserves empty completed and expired updates", () => {
    const result = parseSpeakingHistory(page([rawSession(3, { events: [], transcript: "private" }), rawSession(4, { status: "expired", events: [], library_item_id: null })]));
    expect(result.sessions[0].events).toEqual([]);
    expect(result.sessions[1].libraryItemId).toBeNull();
    expect(JSON.stringify(result)).not.toContain("private");
  });
  it.each([
    page([rawSession(3, { status: "unknown" })]), page([rawSession(3, { occurred_at: "yesterday" })]),
    page([rawSession(3, { library_item_id: "not-a-uuid" })]), page([rawSession(3, { language_code: "xx" })]),
    page([rawSession(3, { status: "projecting" })]), page([rawSession(3, { targets: [] })]),
    page([rawSession(), rawSession()]), page([rawSession(3, { targets: Array(13).fill({ concept_id: WORD, text: "x" }) })]),
    page([rawSession(3, { events: [{ concept_id: ID(8), text: "foreign", kind: "framed_use" }] })]),
    { sessions: [], next_cursor: "untrusted!" },
  ])("rejects malformed or ungrounded history", raw => { expect(() => parseSpeakingHistory(raw)).toThrow(); });

  it("serializes only language, owned video and opaque cursor selectors", async () => {
    const get = vi.fn(async () => page([])); const api = new ProgressApi({ get } as never);
    await api.loadSpeakingHistory("zh", ITEM, "opaque_cursor");
    expect(get).toHaveBeenCalledWith("/learner/me/speaking-sessions", { query: { language_code: "zh", library_item_id: ITEM, cursor: "opaque_cursor", limit: "20" } });
  });
});

describe("current server word stages", () => {
  it("suggests saved active/backlog words without changing status or conflating known marks with usage", () => {
    const values = [word(0), word(3, { conceptId: ID(4), status: "active", nextReviewAt: NOW }),
      word(4, { conceptId: ID(5) }), word(0, { conceptId: ID(6), status: "suspended" }),
      word(1, { conceptId: ID(7), status: "known", saved: false, nextReviewAt: NOW })];
    const before = JSON.stringify(values), result = wordProgress(values, Date.parse(NOW));
    expect(result.stages).toEqual([2, 1, 0, 1, 1, 0]);
    expect(result.toPractise.map(x => x.conceptId)).toEqual([WORD, ID(4)]);
    expect(result.due.map(x => x.conceptId)).toEqual([ID(4), ID(7)]);
    expect(JSON.stringify(values)).toBe(before);
  });
});

describe("L4 learning progress screen", () => {
  it("shows actual server rungs independently of individual history events and never writes", async () => {
    const api = mount();
    expect(await screen.findByRole("heading", { name: "Learning progress" })).toBeVisible();
    await screen.findByLabelText("Word stages");
    const summary = screen.getByLabelText("Word stages");
    expect(within(summary).getByText("Seen").parentElement).toHaveTextContent("1");
    expect(within(summary).getByText("Used with a hint").parentElement).toHaveTextContent("0");
    expect(await screen.findByText(/Used with support/)).toBeVisible();
    expect(api.list).toHaveBeenCalledWith("en"); expect(api.writes).not.toHaveBeenCalled();
    expect(screen.queryByRole("link", { name: "Practise with your agent" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Watch this video" })).toHaveAttribute("href", `/library/videos/${ITEM}/watch`);
  });

  it("does not call a completed empty result incorrect or upgrade a word from it", async () => {
    mount({ history: async () => parseSpeakingHistory(page([rawSession(3, { events: [] })])) });
    expect(await screen.findByText("No reliable word use was confirmed in this session.")).toBeVisible();
    expect(screen.queryByText("About these results")).not.toBeInTheDocument();
    expect(screen.queryByText(/does not mean your whole conversation was incorrect/)).not.toBeInTheDocument();
    expect(within(screen.getByLabelText("Word stages")).getByText("Seen").parentElement).toHaveTextContent("1");
  });

  it("loads older pages with a cursor and preserves the currently visible page", async () => {
    const api = mount({ history: async (_language, _video, cursor) => parseSpeakingHistory(cursor ? page([rawSession(4, { library_item_id: null, events: [] })]) : page([rawSession()], "older_cursor")) });
    await userEvent.click(await screen.findByRole("button", { name: "Load older sessions" }));
    expect(await screen.findByRole("heading", { name: "Speaking practice" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "A real video" })).toBeVisible();
    expect(api.load).toHaveBeenLastCalledWith("en", undefined, "older_cursor");
  });

  it("switches language without changing learner settings and resets the history video filter", async () => {
    const api = mount({ path: `/learning-progress?video=${ITEM}`, history: async language => parseSpeakingHistory(page([rawSession(3, { language_code: language, library_item_id: null })])) });
    await screen.findByRole("heading", { name: "Learning progress" });
    await waitFor(() => expect(api.load).toHaveBeenCalledWith("en", ITEM, undefined));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Learning language" }), "zh");
    await waitFor(() => expect(api.load).toHaveBeenLastCalledWith("zh", undefined, undefined));
    expect(screen.getByRole("combobox", { name: "History for video" })).toHaveValue("");
    expect(api.writes).not.toHaveBeenCalled();
  });

  it("filters only history by an owned video and leaves language-wide stages intact", async () => {
    const api = mount(); await screen.findByRole("heading", { name: "A real video" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "History for video" }), ITEM);
    await waitFor(() => expect(api.load).toHaveBeenLastCalledWith("en", ITEM, undefined));
    expect(screen.queryByText("About these results")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Word stages")).toBeVisible();
    expect(api.list.mock.calls.every(args => args[0] === "en" && args.length === 1)).toBe(true);
  });

  it("does not query an invalid video selector and lets the learner clear it", async () => {
    const api = mount({ path: "/learning-progress?video=bad" });
    expect(await screen.findByRole("alert")).toHaveTextContent("video filter is not valid");
    expect(api.load).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Clear video filter" }));
    await waitFor(() => expect(api.load).toHaveBeenCalledWith("en", undefined, undefined));
  });

  it("keeps a missing/deleted video's metadata but offers no unowned video link", async () => {
    mount({ history: async () => parseSpeakingHistory(page([rawSession(3, { library_item_id: ID(99) })])) });
    expect(await screen.findByRole("heading", { name: "Video unavailable" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Watch this video" })).not.toBeInTheDocument();
  });

  it("keeps word stages available when history fails and retries only reads", async () => {
    let failed = true;
    const api = mount({ history: async () => { if (failed) throw Error("private diagnostic"); return parseSpeakingHistory(page([])); } });
    await screen.findByText("Your speaking history could not be loaded.");
    expect(screen.getByLabelText("Word stages")).toBeVisible(); expect(screen.queryByText("private diagnostic")).not.toBeInTheDocument();
    failed = false; await userEvent.click(screen.getByRole("button", { name: "Retry speaking history" }));
    expect(await screen.findByText(/No speaking updates yet/)).toBeVisible(); expect(api.writes).not.toHaveBeenCalled();
  });

  it("shows unknown stages rather than zero evidence after a failed word read", async () => {
    mount({ list: async () => { throw Error("offline"); } });
    await screen.findByText("Your word stages could not be loaded.");
    expect(screen.queryByLabelText("Word stages")).not.toBeInTheDocument();
    expect(screen.queryByText("No words are currently due on your review schedule.")).not.toBeInTheDocument();
  });

  it("refreshes current rungs when a previously pending session completes", async () => {
    let completed = false;
    const api = mount({ list: async () => ({ words: [word(completed ? 3 : 0)], summary: null }),
      history: async () => parseSpeakingHistory(page([rawSession(3, { status: completed ? "completed" : "processing", events: completed ? rawSession().events : [] })])) });
    await screen.findByText("Reviewing saved word use…");
    await waitFor(() => expect(screen.getByLabelText("Word stages")).toHaveTextContent("Seen1"));
    completed = true;
    await act(async () => { await api.query.invalidateQueries({ queryKey: ["speaking-history"] }); });
    await waitFor(() => expect(within(screen.getByLabelText("Word stages")).getByText("Used with a hint").parentElement).toHaveTextContent("1"));
    expect(api.list.mock.calls.length).toBeGreaterThan(1); expect(api.writes).not.toHaveBeenCalled();
  });


  it("retains loaded history but marks it stale when refreshing fails", async () => {
    let offline = false;
    const api = mount({ history: async () => { if (offline) throw Error("private diagnostic"); return parseSpeakingHistory(page()); } });
    await screen.findByRole("heading", { name: "A real video" });
    offline = true;
    await act(async () => { await api.query.invalidateQueries({ queryKey: ["speaking-history"] }); });
    expect(screen.getByRole("heading", { name: "A real video" })).toBeVisible();
    expect(await screen.findByRole("alert")).toHaveTextContent("Loaded history may be out of date");
    expect(screen.queryByText("private diagnostic")).not.toBeInTheDocument();
    expect(api.writes).not.toHaveBeenCalled();
  });

  it("requires a successfully loaded language profile before reading progress", async () => {
    const api = mount({ profileFail: true });
    await screen.findByText("Your learning language could not be loaded.");
    expect(api.list).not.toHaveBeenCalled(); expect(api.load).not.toHaveBeenCalled();
  });
});
