import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { parseGrammarCatalog } from "./GrammarReview";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { GrammarShelf } from "../words/GrammarShelf";
import { ReviewScreen } from "./ReviewScreen";

const question = { id: "en.a1.test.1", grammar_key: "en.a1.test", prompt: "Synthetic question",
  options: ["a", "b", "c", "d"].map(id => ({ id, text: `Option ${id}` })) };
const catalog = { language: "en", support_language: "vi", levels: ["A1"], bank_hash: "a".repeat(64),
  topics: [{ key: "test", title: "Test topic" }],
  points: [{ key: question.grammar_key, title: "Test point", topic_key: "test", correct_count: 0, incorrect_count: 0 }], questions: [] };
function mount(client: object) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ client } as AppContainer}><GrammarShelf toggle={null} /></ContainerProvider>
  </QueryClientProvider>);
}

describe("grammar review", () => {
  it("sends the old grammar page to the notebook's Grammar tab", async () => {
    const At = () => { const location = useLocation(); return <p>at {location.pathname}{location.search}</p>; };
    render(<MemoryRouter initialEntries={["/review/quick?mode=grammar&group_id=notebook&question_type=cloze"]}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ContainerProvider container={{ client: { get: async () => catalog },
          onboarding: { loadProfile: async () => ({ learning_language: "en", support_language: "vi" }) },
        } as unknown as AppContainer}>
          <Routes><Route path="/review/quick" element={<ReviewScreen />} /><Route path="*" element={<At />} /></Routes>
        </ContainerProvider>
      </QueryClientProvider></MemoryRouter>);
    expect(await screen.findByText("at /words/lists?tab=grammar")).toBeInTheDocument();
  });
  it("shows an honest empty state for unapproved banks", async () => {
    const get = vi.fn().mockResolvedValue({ ...catalog, levels: [], bank_hash: null, points: [], topics: [] });
    const post = vi.fn(); mount({ get, post });
    expect(await screen.findByText(/is being prepared/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Practise now" })).toBeDisabled();
    expect(post).not.toHaveBeenCalled();
  });
  it("uses stored selectors and retries with the same attempt after an unknown network outcome", async () => {
    const get = vi.fn().mockImplementation(async (_path, options) => ({ ...catalog, questions: options ? [question] : [] }));
    const post = vi.fn().mockRejectedValueOnce(new Error("network"))
      .mockImplementation(async (_path, body) => ({ attempt_id: body.attempt_id, question_id: body.question_id,
        is_correct: false, correct_option_id: "b", explanation: "Stored explanation" }));
    mount({ get, post }); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Practise now" }));
    await user.click(await screen.findByLabelText("Option a"));
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/send it again/);
    expect(screen.getByLabelText("Option b")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText("Stored explanation")).toBeInTheDocument();
    expect(post.mock.calls[0][1]).toEqual(post.mock.calls[1][1]);
    expect(Object.keys(post.mock.calls[0][1]).sort()).toEqual(["attempt_id", "bank_hash", "question_id", "selected_option_id"]);
    await user.click(screen.getByRole("button", { name: "Next question" }));
    expect(await screen.findByText("Practice round complete.")).toBeInTheDocument();
  });
  it("rejects malformed choices, counts and hashes", () => {
    for (const value of [{ ...catalog, bank_hash: "bad" }, { ...catalog, points: [{ ...catalog.points[0], correct_count: -1 }] },
      { ...catalog, questions: [{ ...question, options: [question.options[0]] }] }]) {
      expect(() => parseGrammarCatalog(value)).toThrow();
    }
  });
});

describe("grammar points in the notebook", () => {
  const lesson = { summary: "Short summary.", rules: ["Rule one."], examples: [{ text: "She works.", meaning: "Cô ấy làm việc." }, { text: "He runs.", meaning: "Anh ấy chạy." }],
    mistakes: [{ wrong: "She work.", right: "She works.", why: "Add -s." }] };
  it("shows a lesson for a point that has one and starts just that point", async () => {
    const withLesson = { ...catalog, points: [{ ...catalog.points[0], lesson }] };
    const get = vi.fn().mockImplementation(async (_path, options) => ({ ...withLesson, questions: options ? [question] : [] }));
    mount({ get, post: vi.fn() }); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Test point/ }));
    expect(screen.getByRole("heading", { name: "Test point" })).toBeVisible();
    expect(screen.getByText("Short summary.")).toBeVisible();
    expect(screen.getByText("Rule one.")).toBeVisible();
    expect(screen.getByText("She works.", { selector: "b" })).toBeVisible();
    expect(screen.getByText("Add -s.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Practise this point" }));
    expect(await screen.findByText("Synthetic question")).toBeInTheDocument();
    expect(get).toHaveBeenLastCalledWith("/learner/me/grammar-review", { query: { level: "A1", grammar_key: "en.a1.test" } });
  });
  it("says when a point has no lesson and reads another level when chosen", async () => {
    const get = vi.fn().mockImplementation(async (_path, options) => ({ ...catalog, levels: ["A1", "A2"], questions: options ? [question] : [] }));
    mount({ get, post: vi.fn() }); const user = userEvent.setup();
    expect(await screen.findByRole("button", { name: "A2" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Test point/ }));
    expect(screen.getByText("This point has no lesson yet.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "A2" }));
    await vi.waitFor(() => expect(get).toHaveBeenCalledWith("/learner/me/grammar-review", { query: { level: "A2" } }));
    expect(screen.getByRole("button", { name: "A2" })).toHaveAttribute("aria-pressed", "true");
  });
});
