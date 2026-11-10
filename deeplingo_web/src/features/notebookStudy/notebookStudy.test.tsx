import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { startPcmRecorder } from "../../lib/audio/pcmRecorder";
import type { ApiClient } from "../../lib/api/apiClient";
import { LearningSessionApi } from "../learningSession/learningSessionApi";
import { QuickReviewScreen } from "../learningSession/QuickReviewScreen";
import { FlashcardScreen } from "./FlashcardScreen";
import { PracticeScreen } from "./PracticeScreen";
import { PronounceDialog } from "./PronounceDialog";
import { ReviewSetupSheet } from "./ReviewSetupSheet";
import { WritingScreen } from "./WritingScreen";
import { buildQuestions, reviewHref, sentenceParts, typedMatches, type PracticeRouteState } from "./studySession";
import type { StudyWord } from "./studyTypes";

const hanzi = vi.hoisted(() => ({
  options: null as null | Record<string, (...args: unknown[]) => void>,
  create: vi.fn(),
}));
vi.mock("hanzi-writer", () => ({ default: { create: hanzi.create } }));
vi.mock("../../lib/audio/pcmRecorder", async (original) => ({
  ...(await original<typeof import("../../lib/audio/pcmRecorder")>()),
  startPcmRecorder: vi.fn(),
}));

const word = (id: string, text: string, gloss: string | null, extra: Partial<StudyWord> = {}): StudyWord => ({
  conceptId: id, languageCode: "en", text, traditional: null, reading: null, gloss, note: null, favorite: false, ...extra,
});
const listWord = (id: string, text: string, gloss: string) => ({
  conceptId: id, text, gloss, status: "active", rung: 1, levelLabel: null, aboveLevel: false, reading: null, traditional: null,
  note: null, favorite: false, selfUsage: null,
});
const WORDS = [listWord("a", "airport", "san bay"), listWord("b", "bridge", "cay cau"), listWord("c", "cloud", "dam may")];

function fakes() {
  return {
    notebook: {
      rateMemory: vi.fn(async () => "2026-11-10T00:00:00Z"),
      setPersonal: vi.fn(async () => ({})),
      assessPronunciation: vi.fn(async () => ({ text: "airport", band: "good", pronunciation: 82, accuracy: 80, fluency: 80 })),
      audioUrl: vi.fn(async () => "blob:audio"),
      images: vi.fn(async () => []),
    },
    lists: { detail: vi.fn(async () => ({ id: "nb1", languageCode: "en", name: "Trip", words: WORDS, waiting: [] })) },
    words: { list: vi.fn(), examples: vi.fn(async () => []), writeExample: vi.fn() },
    onboarding: { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) },
  };
}
type Fakes = ReturnType<typeof fakes>;

function Where() {
  const location = useLocation();
  return <output data-testid="where" data-state={JSON.stringify(location.state)}>{location.pathname + location.search}</output>;
}

function mount(container: Fakes, ui: React.ReactNode, entry: string | { pathname: string; state: unknown }, path: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ContainerProvider container={container as unknown as AppContainer}>
          <Routes><Route path={path} element={ui} /><Route path="*" element={<Where />} /></Routes>
        </ContainerProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

const openFlashcards = async (api: Fakes) => {
  const view = mount(api, <FlashcardScreen />, "/notebook/nb1/flashcards", "/notebook/:scope/flashcards");
  await screen.findByRole("button", { name: "Show the answer" });
  return view;
};
const counter = () => screen.getByTestId("flashcard").querySelector(".st-corner-count")?.textContent;

describe("flashcards", () => {
  const memory = (name: string) => within(screen.getByRole("group", { name: "Memory" })).getByRole("button", { name });

  it("sends Memory to the schedule and Can use to the learner's own mark, as two separate calls", async () => {
    const api = fakes();
    await openFlashcards(api);
    await userEvent.click(screen.getByRole("button", { name: "Show the answer" }));

    await userEvent.click(within(screen.getByRole("group", { name: "Can use" })).getByRole("button", { name: "With a hint" }));
    await waitFor(() => expect(api.notebook.setPersonal).toHaveBeenCalledWith("a", { self_usage: "with_help" }));
    expect(api.notebook.rateMemory).not.toHaveBeenCalled();
    // Saving Can use stays on the card and shows the saved value.
    expect(counter()).toBe("1 / 3");
    expect(await screen.findByText("Can use: With a hint")).toBeInTheDocument();

    await userEvent.click(memory("Unsure"));
    await waitFor(() => expect(counter()).toBe("2 / 3"));
    // The last rating waits so one step back can take it back; the next card's rating sends it.
    expect(api.notebook.rateMemory).not.toHaveBeenCalled();
    await userEvent.click(memory("Remembered"));
    await waitFor(() => expect(api.notebook.rateMemory).toHaveBeenCalledWith("a", "unsure"));
    expect(api.notebook.rateMemory).toHaveBeenCalledTimes(1);
    expect(api.notebook.setPersonal).toHaveBeenCalledTimes(1);
  });

  it("rates from the front of the card, as Hanzii does, and keeps Can use for the back", async () => {
    const api = fakes();
    await openFlashcards(api);
    expect(memory("Remembered")).toBeEnabled();
    expect(screen.queryByRole("group", { name: "Can use" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Next card" })).not.toBeInTheDocument();
    await userEvent.click(memory("Remembered"));
    await waitFor(() => expect(counter()).toBe("2 / 3"));
  });

  it("shows an error and stays on the card when the waiting rating cannot be sent", async () => {
    const api = fakes();
    api.notebook.rateMemory.mockRejectedValueOnce(new ApiError("network", null, { message: "offline" }));
    await openFlashcards(api);
    await userEvent.click(memory("Remembered"));
    await waitFor(() => expect(counter()).toBe("2 / 3"));
    await userEvent.click(memory("Not yet"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your rating could not be saved");
    expect(counter()).toBe("2 / 3");
    await userEvent.click(memory("Not yet"));
    await waitFor(() => expect(counter()).toBe("3 / 3"));
    expect(api.notebook.rateMemory).toHaveBeenLastCalledWith("a", "remembered");
  });

  it("one step back takes the last rating back, so the card is rated again and sent once", async () => {
    const api = fakes();
    await openFlashcards(api);
    await userEvent.click(memory("Not yet"));
    await waitFor(() => expect(counter()).toBe("2 / 3"));
    expect(screen.getByText("Not yet 1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Previous card" }));
    expect(counter()).toBe("1 / 3");
    expect(screen.getByText("Not yet 0")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous card" })).toBeDisabled();
    await userEvent.click(memory("Remembered"));
    await userEvent.click(memory("Unsure"));
    await waitFor(() => expect(counter()).toBe("3 / 3"));
    expect(api.notebook.rateMemory.mock.calls).toEqual([["a", "remembered"]]);
  });

  it("sends the last rating when the deck ends and when the page is left", async () => {
    const api = fakes();
    const view = await openFlashcards(api);
    await userEvent.click(memory("Remembered"));
    await userEvent.click(memory("Unsure"));
    await userEvent.click(memory("Not yet"));
    await waitFor(() => expect(api.notebook.rateMemory).toHaveBeenCalledWith("c", "not_yet"));
    expect(api.notebook.rateMemory).toHaveBeenCalledTimes(3);
    view.unmount();
    expect(api.notebook.rateMemory).toHaveBeenCalledTimes(3);

    const again = fakes();
    const second = await openFlashcards(again);
    await userEvent.click(memory("Unsure"));
    second.unmount();
    expect(again.notebook.rateMemory).toHaveBeenCalledWith("a", "unsure", true);
  });

  it("treats a swipe as the matching Memory rating", async () => {
    const api = fakes();
    await openFlashcards(api);
    const card = () => screen.getByTestId("flashcard");
    // jsdom has no PointerEvent, so fireEvent.pointer* would lose clientX.
    const pointer = (type: string, clientX: number) => fireEvent(card(), new MouseEvent(type, { bubbles: true, clientX }));
    const swipe = (to: number) => {
      pointer("pointerdown", 300);
      pointer("pointermove", to);
      pointer("pointerup", to);
    };
    swipe(100);
    await waitFor(() => expect(counter()).toBe("2 / 3"));
    swipe(500);
    await waitFor(() => expect(api.notebook.rateMemory).toHaveBeenCalledWith("a", "not_yet"));
  });

  it("flips from the keyboard and saves favorite and note through the personal marks", async () => {
    const api = fakes();
    await openFlashcards(api);
    screen.getByRole("button", { name: "Show the answer" }).focus();
    await userEvent.keyboard("{Enter}");
    expect(screen.getByRole("button", { name: "Show the word" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Favorite" }));
    await waitFor(() => expect(api.notebook.setPersonal).toHaveBeenCalledWith("a", { favorite: true }));
    await userEvent.click(screen.getByRole("button", { name: "Note" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "gate B");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.notebook.setPersonal).toHaveBeenCalledWith("a", { note: "gate B" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

describe("review setup", () => {
  const list = [word("a", "airport", "san bay"), word("b", "bridge", "cay cau")];
  const open = (scope = "nb1", preselected = ["a"]) => mount(fakes(), <ReviewSetupSheet scope={scope} words={list} preselected={preselected} onClose={() => undefined} />, "/sheet", "/sheet");
  const flipSwitch = (name: string) => userEvent.click(screen.getByRole("button", { name }));
  const where = () => screen.findByTestId("where");

  it("sends schedule types to the server-graded review with the chosen words", async () => {
    open();
    await flipSwitch("Start");
    expect((await where()).textContent).toBe("/review/quick?mode=review&group_id=nb1&concept_ids=a");
  });

  it("asks for cloze when only Fill in the blank is on", async () => {
    open();
    await flipSwitch("Multiple choice");
    await flipSwitch("Fill in the blank");
    await flipSwitch("Start");
    expect((await where()).textContent).toBe("/review/quick?mode=review&question_type=cloze&group_id=nb1&concept_ids=a");
  });

  it("sends any extra type to practice and keeps the server review for the end", async () => {
    open();
    await flipSwitch("Match pairs");
    await flipSwitch("Start");
    const target = await where();
    expect(target.textContent).toBe("/notebook/nb1/practice");
    const state = JSON.parse(target.dataset.state!) as PracticeRouteState;
    expect(state.conceptIds).toEqual(["a"]);
    expect(state.types).toEqual(["match"]);
    expect(state.reviewHref).toBe("/review/quick?mode=review&group_id=nb1&concept_ids=a");
  });

  it("offers no server review when only extra practice is on", async () => {
    open();
    await flipSwitch("Multiple choice");
    await flipSwitch("Write the word");
    await flipSwitch("Start");
    expect((JSON.parse((await where()).dataset.state!) as PracticeRouteState).reviewHref).toBeNull();
  });

  it("cannot start with no words or no type", async () => {
    open("nb1", []);
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    await flipSwitch("Select all");
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
    await flipSwitch("Multiple choice");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("keeps a chosen list within the server's limit, and drops the filter for a whole notebook", () => {
    const ids = Array.from({ length: 60 }, (_, i) => `id${i}`);
    expect(reviewHref("level-2", ids, "mcq", true).match(/concept_ids/g)).toHaveLength(50);
    expect(reviewHref("nb1", ids, "mcq", false).match(/concept_ids/g)).toHaveLength(50);
    expect(reviewHref("nb1", ids, "mcq", true)).toBe("/review/quick?mode=review&group_id=nb1");
    expect(reviewHref("level-2", ["x"], "mcq", false)).toBe("/review/quick?mode=review&concept_ids=x");
    expect(reviewHref("nb1", ["x"], "cloze", false)).toBe("/review/quick?mode=review&question_type=cloze&group_id=nb1&concept_ids=x");
    expect(reviewHref("nb1", ["x"], "both", false)).toBe("/review/quick?mode=review&then=cloze&group_id=nb1&concept_ids=x");
  });
});

describe("server-graded review with chosen words", () => {
  it("passes the chosen words from the URL into the session start", async () => {
    const startQuickReview = vi.fn(async () => { throw new ApiError("conflict", 409, { code: "quick_review_empty" }); });
    const api = { ...fakes(), learningSession: { startQuickReview, nextQuickReview: vi.fn(), attempts: { submitAnswer: vi.fn() } } };
    mount(api as unknown as Fakes, <QuickReviewScreen />, "/review/quick?mode=review&group_id=nb1&concept_ids=a&concept_ids=b", "/review/quick");
    await waitFor(() => expect(startQuickReview).toHaveBeenCalledWith("nb1", "mcq", ["a", "b"]));
  });

  it("sends each chosen word as a repeated concept_ids parameter", async () => {
    const post = vi.fn(async () => ({ session_id: "11111111-1111-1111-1111-111111111111", status: "active", activity_count: 1, created: true, next_session_activity_id: "22222222-2222-2222-2222-222222222222" }));
    await new LearningSessionApi({ post } as unknown as ApiClient).startQuickReview("nb1", "cloze", ["a", "b"]).catch(() => undefined);
    expect(post).toHaveBeenCalledWith("/learner/me/quick-review/sessions?group_id=nb1&question_type=cloze&concept_ids=a&concept_ids=b", {});
  });
});

describe("extra practice", () => {
  const state = (over: Partial<PracticeRouteState>): PracticeRouteState => ({
    conceptIds: ["a"], types: ["write"], display: { showAnswer: true, images: false, reading: true }, reviewHref: null, ...over,
  });
  const open = (api: Fakes, session: PracticeRouteState) =>
    mount(api, <PracticeScreen />, { pathname: "/notebook/nb1/practice", state: session }, "/notebook/:scope/practice");
  const nothingWritten = (api: Fakes) => {
    expect(api.notebook.rateMemory).not.toHaveBeenCalled();
    expect(api.notebook.setPersonal).not.toHaveBeenCalled();
    expect(api.words.writeExample).not.toHaveBeenCalled();
  };

  it("grades on the client, writes nothing and says so on the summary", async () => {
    const api = fakes();
    open(api, state({ reviewHref: "/review/quick?mode=review&concept_ids=a" }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Type the word" }), "Airport");
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText("Correct")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("1/1")).toBeInTheDocument();
    expect(screen.getByText("Extra practice does not change your review schedule or word levels.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue to scheduled review" })).toHaveAttribute("href", "/review/quick?mode=review&concept_ids=a");
    nothingWritten(api);
  });

  it("shows the answer after a wrong try, and offers no server review when none was chosen", async () => {
    const api = fakes();
    open(api, state({}));
    await userEvent.type(await screen.findByRole("textbox", { name: "Type the word" }), "train");
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText("Not quite · Answer: airport — san bay")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("0/1")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Continue to scheduled review" })).not.toBeInTheDocument();
    nothingWritten(api);
  });

  it("reads examples without seeding, and skips words that have none", async () => {
    const api = fakes();
    open(api, state({ types: ["order"], conceptIds: ["a"] }));
    expect(await screen.findByText(/nothing to practise/)).toBeInTheDocument();
    expect(api.words.examples).toHaveBeenCalledWith("a", true);
    nothingWritten(api);
  });

  it("completes a sentence by moving its parts", async () => {
    const api = fakes();
    api.words.examples.mockResolvedValue([{ id: "e", text: "The airport is big.", startCodepoint: null, endCodepoint: null, translation: "San bay lon",
      sourceKind: "dictionary", aiGenerated: false, sourceName: null, licenseName: null, licenseUrl: null, sourceUrl: null, author: null }] as never);
    open(api, state({ types: ["order"] }));
    const bank = await screen.findByTestId("order-bank");
    for (const part of ["The", "airport", "is", "big"]) await userEvent.click(within(bank).getByRole("button", { name: part }));
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText("Correct")).toBeInTheDocument();
    nothingWritten(api);
  });

  it("matches pairs and counts a wrong pair against the question", async () => {
    const api = fakes();
    open(api, state({ types: ["match"], conceptIds: ["a", "b"] }));
    const words = await screen.findAllByRole("group", { name: "Words" });
    const meanings = screen.getByRole("group", { name: "Meanings" });
    await userEvent.click(within(words[0]).getByRole("button", { name: "airport" }));
    await userEvent.click(within(meanings).getByRole("button", { name: "cay cau" }));
    expect(screen.getByRole("status")).toHaveTextContent("do not match");
    for (const [left, right] of [["airport", "san bay"], ["bridge", "cay cau"], ["cloud", "dam may"]]) {
      await userEvent.click(within(words[0]).getByRole("button", { name: left }));
      await userEvent.click(within(meanings).getByRole("button", { name: right }));
    }
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(screen.getByText("Not quite")).toBeInTheDocument();
    nothingWritten(api);
  });

  it("asks what to practise when opened without a chosen session", async () => {
    const api = fakes();
    mount(api, <PracticeScreen />, "/notebook/nb1/practice", "/notebook/:scope/practice");
    expect(await screen.findByRole("dialog", { name: "Review settings" })).toBeInTheDocument();
  });

  it("splits sentences and accepts either written form", () => {
    expect(sentenceParts("Don't go, please!", "en")).toEqual(["Don't", "go", "please"]);
    expect(sentenceParts("我喜欢。", "zh").join("")).toBe("我喜欢");
    expect(typedMatches(" Airport. ", word("a", "airport", null))).toBe(true);
    expect(typedMatches("學", word("x", "学", null, { traditional: "學" }))).toBe(true);
    expect(typedMatches("", word("a", "airport", null))).toBe(false);
  });

  it("gives a word another type when it cannot make the one in turn", () => {
    const questions = buildQuestions([word("a", "airport", "san bay")], [], ["order", "speak"], new Map());
    expect(questions.map((question) => question.kind)).toEqual(["speak", "speak"]);
  });
});

describe("pronunciation", () => {
  const list = [word("a", "airport", "san bay"), word("b", "bridge", "cay cau")];
  const recorder = (seconds = 1) => ({ takeChunk: vi.fn(), stop: vi.fn(() => new Int16Array(16_000 * seconds)), dispose: vi.fn() });

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:attempt");
    URL.revokeObjectURL = vi.fn();
  });

  it("stops the microphone when the dialog closes", async () => {
    const mic = recorder();
    vi.mocked(startPcmRecorder).mockResolvedValue(mic);
    const onClose = vi.fn();
    mount(fakes(), <PronounceDialog words={list} onClose={onClose} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await screen.findByRole("button", { name: "Stop recording" });
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(mic.dispose).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("stops the microphone on unmount and when Escape closes it", async () => {
    const mic = recorder();
    vi.mocked(startPcmRecorder).mockResolvedValue(mic);
    const onClose = vi.fn();
    const view = mount(fakes(), <PronounceDialog words={list} onClose={onClose} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await screen.findByRole("button", { name: "Stop recording" });
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
    expect(mic.dispose).toHaveBeenCalledTimes(1);
    view.unmount();
    expect(mic.dispose.mock.calls.length).toBeGreaterThanOrEqual(1);
  });

  it("scores the attempt with the word's language and offers replay", async () => {
    vi.mocked(startPcmRecorder).mockResolvedValue(recorder());
    const api = fakes();
    mount(api, <PronounceDialog words={list} initialIndex={1} onClose={() => undefined} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    expect(await screen.findByText(/Pronunciation score: 82/)).toBeInTheDocument();
    expect(screen.getByText(/Good job/)).toBeInTheDocument();
    expect(api.notebook.assessPronunciation).toHaveBeenCalledWith("en", "bridge", expect.any(Blob));
    expect(screen.getByRole("button", { name: "Replay your attempt" })).toBeEnabled();
  });

  it("explains a missing voice consent", async () => {
    vi.mocked(startPcmRecorder).mockResolvedValue(recorder());
    const api = fakes();
    api.notebook.assessPronunciation.mockRejectedValueOnce(new ApiError("conflict", 409, { code: "voice_consent_required" }));
    mount(api, <PronounceDialog words={list} onClose={() => undefined} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Allow voice processing");
  });
});

describe("writing", () => {
  const zh = [
    { ...listWord("a", "妈妈", "me"), reading: "māma" },
    { ...listWord("b", "狗", "con cho"), reading: "gǒu" },
  ];
  const zhFakes = () => {
    const api = fakes();
    api.lists.detail.mockResolvedValue({ id: "nb1", languageCode: "zh", name: "Han", words: zh, waiting: [] } as never);
    return api;
  };
  const writer = () => ({
    quiz: vi.fn(async (options: { onComplete?: () => void }) => { hanzi.options = options as never; }),
    cancelQuiz: vi.fn(), hideCharacter: vi.fn(), hideOutline: vi.fn(), showOutline: vi.fn(), animateCharacter: vi.fn(),
  });
  const open = (api: Fakes) => mount(api, <WritingScreen />, "/notebook/nb1/writing", "/notebook/:scope/writing");

  afterEach(() => hanzi.create.mockReset());

  it("starts a stroke quiz on the first character and restarts it with the eraser", async () => {
    const active = writer();
    hanzi.create.mockReturnValue(active);
    open(zhFakes());
    await waitFor(() => expect(active.quiz).toHaveBeenCalledTimes(1));
    expect(hanzi.create.mock.calls[0][1]).toBe("妈");
    await userEvent.click(screen.getByRole("button", { name: "Erase" }));
    expect(active.quiz).toHaveBeenCalledTimes(2);
  });

  it("steps to the next character of the word, then says it is finished", async () => {
    const active = writer();
    hanzi.create.mockReturnValue(active);
    open(zhFakes());
    await waitFor(() => expect(active.quiz).toHaveBeenCalledTimes(1));
    hanzi.options!.onComplete();
    await waitFor(() => expect(hanzi.create).toHaveBeenCalledTimes(2), { timeout: 1500 });
    await waitFor(() => expect(active.quiz).toHaveBeenCalledTimes(2));
    hanzi.options!.onComplete();
    expect(await screen.findByText(/Every stroke/)).toBeInTheDocument();
  });

  it("offers a retry when a character's data cannot be loaded", async () => {
    let failLoad: () => void = () => undefined;
    hanzi.create.mockImplementation((_host: HTMLElement, _character: string, options: { onLoadCharDataError: () => void }) => {
      failLoad = options.onLoadCharDataError;
      return writer();
    });
    open(zhFakes());
    await waitFor(() => expect(hanzi.create).toHaveBeenCalledTimes(1));
    failLoad();
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be loaded");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(hanzi.create).toHaveBeenCalledTimes(2));
  });

  it("is for Chinese only", async () => {
    open(fakes());
    expect(await screen.findByText(/for Chinese words/)).toBeInTheDocument();
    expect(hanzi.create).not.toHaveBeenCalled();
  });
});
