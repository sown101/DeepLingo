import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { LookupSheet } from "../concept/LookupSheet";
import { LearningSessionScreen } from "../learningSession/LearningSessionScreen";
import { parseVideoSessionNext } from "../learningSession/learningSessionModels";
import { ids } from "../../contracts/backendV1Fixtures";
import { MyWordsScreen } from "./MyWordsScreen";
import { parseExamples, parseMyWords, type MyWord } from "./wordsModels";

const CONCEPT = "33333333-3333-3333-3333-333333333333";
const LIB = "11111111-1111-1111-1111-111111111111";
const LO = "44444444-4444-4444-4444-444444444444";

const rawWord = {
  concept_id: CONCEPT, language_code: "en", text: "give up", kind: "expression", gloss: "To stop trying.",
  list: "saved", saved: true, save_source: "lookup", added_at: "2026-10-16T00:00:00Z",
  mastery_state: null, mastery_overall: null, next_review_at: null,
};

function word(overrides: Partial<MyWord> = {}): MyWord {
  return { ...parseMyWords({ words: [rawWord] })[0], ...overrides };
}

function mount(ui: React.ReactNode, container: unknown, path = "/", route = "/") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <QueryClientProvider client={queryClient}>
        <ContainerProvider container={container as AppContainer}>
          <Routes><Route path={route} element={ui} /></Routes>
        </ContainerProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("My words models", () => {
  it("parses the server view and rejects an unknown list", () => {
    expect(parseMyWords({ words: [rawWord] })[0]).toMatchObject({ conceptId: CONCEPT, list: "saved", saveSource: "lookup" });
    expect(() => parseMyWords({ words: [{ ...rawWord, list: "mastered" }] })).toThrow(ApiError);
    expect(() => parseMyWords({ words: [{ ...rawWord, saved: "yes" }] })).toThrow(ApiError);
  });
});

describe("My words screen", () => {
  function words() {
    return {
      list: vi.fn(async () => [word(), word({ conceptId: "c2", text: "airport", list: "known", masteryOverall: 0.8 })]),
      remove: vi.fn(async () => undefined),
      search: vi.fn(async () => [{
        entryId: "e1", headword: "take off", level: "A2", sourceName: "Wiktionary", sourceLicense: "CC BY-SA 4.0",
        sourceUrl: "https://en.wiktionary.org/wiki/take_off",
        senses: [{ senseId: "s1", text: "To leave the ground.", partOfSpeech: "verb", reading: null, example: null, meaning: "cất cánh" }],
      }]),
      save: vi.fn(async () => word({ text: "take off" })),
    };
  }
  const onboarding = { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) };

  it("a word out of Quick review says so and can be added back (M1 S7d)", async () => {
    const api = words();
    const learningSession = {
      listQuickReviewSkips: vi.fn().mockResolvedValueOnce({ conceptIds: [CONCEPT], words: [{ conceptId: CONCEPT, text: "give up" }] })
        .mockResolvedValue({ conceptIds: [], words: [] }),
      restoreQuickReviewWord: vi.fn(async () => undefined),
    };
    mount(<MyWordsScreen />, { words: api, onboarding, learningSession });
    expect(await screen.findByText("Not in Quick review")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add give up back to Quick review" }));
    expect(learningSession.restoreQuickReviewWord).toHaveBeenCalledWith(CONCEPT);
    await waitFor(() => expect(screen.queryByText("Not in Quick review")).not.toBeInTheDocument());
  });

  it("a looked-up word removed from Quick review is listed and can be added back (M1 S7d)", async () => {
    const LOOKED = "44444444-4444-4444-4444-444444444444";
    const learningSession = {
      listQuickReviewSkips: vi.fn().mockResolvedValueOnce({ conceptIds: [LOOKED], words: [{ conceptId: LOOKED, text: "give in" }] })
        .mockResolvedValue({ conceptIds: [], words: [] }),
      restoreQuickReviewWord: vi.fn(async () => undefined),
    };
    mount(<MyWordsScreen />, { words: words(), onboarding, learningSession });
    expect(await screen.findByRole("heading", { name: "Out of Quick review" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add give in back to Quick review" }));
    expect(learningSession.restoreQuickReviewWord).toHaveBeenCalledWith(LOOKED);
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Out of Quick review" })).not.toBeInTheDocument());
  });

  it("lists saved and known words, filters and removes", async () => {
    const api = words();
    mount(<MyWordsScreen />, { words: api, onboarding });
    expect(await screen.findByText("give up")).toBeInTheDocument();
    expect(api.list).toHaveBeenCalledWith("en");
    // M1 Q1: mastery is not shown on web.
    expect(screen.queryByText(/Mastery/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: /Known/ }));
    expect(screen.queryByText("give up")).not.toBeInTheDocument();
    expect(screen.getByText("airport")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Remove airport" }));
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith("c2"));
  });

  it("adds a word by hand by choosing one dictionary sense", async () => {
    const api = words();
    mount(<MyWordsScreen />, { words: api, onboarding });
    await userEvent.type(await screen.findByLabelText("Add a word"), "take off");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    const result = await screen.findByText("(To leave the ground.)");
    expect(screen.getByText("cất cánh", { exact: false })).toBeInTheDocument();
    await userEvent.click(within(result.closest("li")!).getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({
      source: "dictionary", language_code: "en", entry_id: "e1", sense_id: "s1",
    }));
    expect(await screen.findByText(/was added to your words/)).toBeInTheDocument();
  });
});

describe("Examples for a saved word", () => {
  const dictionary = {
    id: "x1", text: "She will give up smoking.", start_codepoint: 9, end_codepoint: 16, translation: null,
    source_kind: "dictionary", ai_generated: false, source_name: "Wiktionary", license_name: "CC BY-SA 4.0",
    license_url: "https://creativecommons.org/licenses/by-sa/4.0/", source_url: "https://en.wiktionary.org/wiki/give_up",
  };
  const generated = {
    id: "x2", text: "I give up, it is too hard.", start_codepoint: 2, end_codepoint: 9, translation: "Tôi bỏ cuộc.",
    source_kind: "generated", ai_generated: true, source_name: null, license_name: null, license_url: null,
    source_url: null,
  };
  const onboarding = { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) };

  it("rejects an unknown source kind", () => {
    expect(parseExamples({ examples: [dictionary, generated] })).toHaveLength(2);
    expect(() => parseExamples({ examples: [{ ...dictionary, source_kind: "web" }] })).toThrow(ApiError);
    expect(() => parseExamples({ examples: [{ ...dictionary, ai_generated: "no" }] })).toThrow(ApiError);
  });

  it("shows a dictionary example with its credit and licence", async () => {
    const api = {
      list: vi.fn(async () => [word()]), remove: vi.fn(), search: vi.fn(), save: vi.fn(),
      examples: vi.fn(async () => parseExamples({ examples: [dictionary] })), writeExample: vi.fn(),
    };
    mount(<MyWordsScreen />, { words: api, onboarding });
    await userEvent.click(await screen.findByRole("button", { name: "Examples for give up" }));
    expect(await screen.findByText("give up", { selector: "mark" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Wiktionary" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "CC BY-SA 4.0" })).toBeInTheDocument();
    expect(screen.queryByText("Example written by AI")).not.toBeInTheDocument();
    expect(api.examples).toHaveBeenCalledWith(CONCEPT);
    expect(api.writeExample).not.toHaveBeenCalled();
  });

  it("credits a Tatoeba sentence with its author and licence", async () => {
    const corpus = {
      id: "x3", text: "How far away is the airport?", start_codepoint: 20, end_codepoint: 27,
      translation: "Sân bay cách đây bao xa?", source_kind: "corpus", ai_generated: false, source_name: "Tatoeba",
      license_name: "CC BY 2.0 FR", license_url: "https://creativecommons.org/licenses/by/2.0/fr/",
      source_url: "https://tatoeba.org/en/sentences/show/1", author: "langulo",
    };
    const api = {
      list: vi.fn(async () => [word()]), remove: vi.fn(), search: vi.fn(), save: vi.fn(),
      examples: vi.fn(async () => parseExamples({ examples: [corpus] })), writeExample: vi.fn(),
    };
    mount(<MyWordsScreen />, { words: api, onboarding });
    await userEvent.click(await screen.findByRole("button", { name: "Examples for give up" }));
    expect(await screen.findByRole("link", { name: "Tatoeba" })).toHaveAttribute(
      "href", "https://tatoeba.org/en/sentences/show/1");
    expect(screen.getByRole("link", { name: "CC BY 2.0 FR" })).toBeInTheDocument();
    expect(screen.getByText(/sentence by langulo/)).toBeInTheDocument();
    expect(screen.queryByText("Example written by AI")).not.toBeInTheDocument();
  });

  it("asks the server to write an example and labels it as written by AI", async () => {
    const api = {
      list: vi.fn(async () => [word()]), remove: vi.fn(), search: vi.fn(), save: vi.fn(),
      examples: vi.fn(async () => []),
      writeExample: vi.fn(async () => parseExamples({ examples: [generated] })),
    };
    mount(<MyWordsScreen />, { words: api, onboarding });
    await userEvent.click(await screen.findByRole("button", { name: "Examples for give up" }));
    await userEvent.click(await screen.findByRole("button", { name: "Find an example" }));
    expect(await screen.findByText("Example written by AI")).toBeInTheDocument();
    expect(screen.getByText("Tôi bỏ cuộc.")).toBeInTheDocument();
    expect(api.writeExample).toHaveBeenCalledWith(CONCEPT);
  });

  it("says so when the server cannot write an example", async () => {
    const api = {
      list: vi.fn(async () => [word()]), remove: vi.fn(), search: vi.fn(), save: vi.fn(),
      examples: vi.fn(async () => []),
      writeExample: vi.fn(async () => { throw new ApiError("server", 503, { message: "x" }); }),
    };
    mount(<MyWordsScreen />, { words: api, onboarding });
    await userEvent.click(await screen.findByRole("button", { name: "Examples for give up" }));
    await userEvent.click(await screen.findByRole("button", { name: "Find an example" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be found");
  });
});

describe("Saving from a lookup", () => {
  it("sends only the span and the offered sense, never a Concept or a list", async () => {
    const save = vi.fn(async () => word());
    const segment = {
      segment_id: "22222222-2222-2222-2222-222222222222", sequence: 1, text: "She finally gave up smoking.",
      start_ms: 0, end_ms: 2000, translation: null, romanizations: [], learning_objects: [],
    };
    const lookup = vi.fn(async () => ({
      segment_id: segment.segment_id, selection_start: 17, selection_end: 19, unit_start: 12, unit_end: 19,
      unit_text: "gave up", unit_kind: "phrase", selection_is_part: true, headword: "give up", reading: null,
      part_of_speech: "verb", dictionary_gloss: "To stop.", sense_id: "enwikt:giveup1", meaning: "từ bỏ", note: null,
      meaning_provenance: "translated_from_sense", level: null,
      source: { name: "Wiktionary", license_name: "CC BY-SA 4.0", license_url: "x", entry_url: "y" },
    }));
    mount(<LookupSheet libraryItemId={LIB} segment={segment} span={{ start: 17, end: 19 }} onClose={vi.fn()} />,
          { playback: { lookup }, words: { save } });
    await userEvent.click(await screen.findByRole("button", { name: "Add to my words" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({
      source: "lookup", library_item_id: LIB, segment_id: segment.segment_id,
      start_codepoint: 17, end_codepoint: 19, sense_id: "enwikt:giveup1",
    }));
    expect(await screen.findByRole("button", { name: "Saved to my words" })).toBeDisabled();
  });
});

describe("I know this", () => {
  it("runs the server's known check and shows its decision", async () => {
    const api = {
      startOrResume: vi.fn(),
      startKnownCheck: vi.fn(async () => ({
        session_id: ids.session, session_type: "practice", status: "completed", activity_count: 1, created: false,
        next_session_activity_id: null,
      })),
      next: vi.fn(async () => ({
        state: parseVideoSessionNext({ session_id: ids.session, status: "completed", activity_count: 1, completed_count: 1,
                                       current_activity: null, known: true }),
        activity: null,
      })),
      attempts: { submitAttempt: vi.fn(), assessAttempt: vi.fn() },
    };
    mount(<LearningSessionScreen knownCheck />, { learningSession: api },
          `/library/videos/${LIB}/known-check/${LO}`, "/library/videos/:libraryItemId/known-check/:learningObjectId");
    expect(await screen.findByText("Marked as known")).toBeInTheDocument();
    expect(api.startKnownCheck).toHaveBeenCalledWith(LIB, LO);
    expect(api.startOrResume).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Quick check" })).toBeInTheDocument();
  });

  it("rejects a non-boolean known flag from the server", () => {
    expect(() => parseVideoSessionNext({ session_id: ids.session, status: "completed", activity_count: 1,
                                         completed_count: 1, current_activity: null, known: "yes" })).toThrow(ApiError);
  });
});

describe("Practise a saved word from its example", () => {
  const api = (overrides: Record<string, unknown> = {}) => ({
    startOrResume: vi.fn(),
    startKnownCheck: vi.fn(),
    startExamplePractice: vi.fn(async () => ({
      session_id: ids.session, session_type: "practice", status: "completed", activity_count: 1, created: false,
      next_session_activity_id: null,
    })),
    next: vi.fn(async () => ({
      state: parseVideoSessionNext({ session_id: ids.session, status: "completed", activity_count: 1, completed_count: 1,
                                     current_activity: null }),
      activity: null,
    })),
    attempts: { submitAttempt: vi.fn(), assessAttempt: vi.fn() },
    ...overrides,
  });

  it("starts from the word id only and never claims the word is known", async () => {
    const learningSession = api();
    mount(<LearningSessionScreen examplePractice />, { learningSession },
          `/words/${CONCEPT}/practice`, "/words/:conceptId/practice");
    expect(await screen.findByText("Practice complete")).toBeInTheDocument();
    expect(learningSession.startExamplePractice).toHaveBeenCalledWith(CONCEPT);
    expect(learningSession.startOrResume).not.toHaveBeenCalled();
    expect(learningSession.startKnownCheck).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Practise a word" })).toBeInTheDocument();
    expect(screen.queryByText("Marked as known")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "My words" })).toHaveAttribute("href", "/words");
  });

  it("explains why a word cannot be practised yet", async () => {
    const learningSession = api({
      startExamplePractice: vi.fn(async () => {
        throw new ApiError("conflict", 409, { code: "practice_needs_more_words", message: "x" });
      }),
    });
    mount(<LearningSessionScreen examplePractice />, { learningSession },
          `/words/${CONCEPT}/practice`, "/words/:conceptId/practice");
    expect(await screen.findByText("Save a few more words to practise this one.")).toBeInTheDocument();
  });

  it("offers Practise only once the word has an example", async () => {
    const onboarding = { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) };
    const examples = parseExamples({ examples: [{
      id: "x1", text: "She will give up smoking.", start_codepoint: 9, end_codepoint: 16, translation: null,
      source_kind: "dictionary", ai_generated: false, source_name: "Wiktionary", license_name: "CC BY-SA 4.0",
      license_url: null, source_url: null,
    }] });
    const words = {
      list: vi.fn(async () => [word()]), remove: vi.fn(), search: vi.fn(), save: vi.fn(),
      examples: vi.fn(async () => examples), writeExample: vi.fn(),
    };
    mount(<MyWordsScreen />, { words, onboarding });
    await userEvent.click(await screen.findByRole("button", { name: "Examples for give up" }));
    expect(await screen.findByRole("link", { name: "Practise this word" }))
      .toHaveAttribute("href", `/words/${CONCEPT}/practice`);
  });
});
