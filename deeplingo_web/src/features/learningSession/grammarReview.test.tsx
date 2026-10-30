import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { GrammarReview, parseGrammarCatalog } from "./GrammarReview";
import { MemoryRouter } from "react-router-dom";
import { ReviewScreen } from "./ReviewScreen";

const question = { id: "en.a1.test.1", grammar_key: "en.a1.test", prompt: "Synthetic question",
  options: ["a", "b", "c", "d"].map(id => ({ id, text: `Option ${id}` })) };
const catalog = { language: "en", support_language: "vi", levels: ["A1"], bank_hash: "a".repeat(64),
  topics: [{ key: "test", title: "Test topic" }],
  points: [{ key: question.grammar_key, title: "Test point", topic_key: "test", correct_count: 0, incorrect_count: 0 }], questions: [] };
function mount(client: object) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ client } as AppContainer}><GrammarReview /></ContainerProvider>
  </QueryClientProvider>);
}

describe("grammar review", () => {
  it("keeps notebook and question-type selectors on the path back to word review without reading notebooks", async () => {
    const list = vi.fn();
    render(<MemoryRouter initialEntries={["/review/quick?mode=grammar&group_id=notebook&question_type=cloze"]}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ContainerProvider container={{ client: { get: async () => catalog }, lists: { list },
          onboarding: { loadProfile: async () => ({ learning_language: "en", support_language: "vi" }) },
        } as unknown as AppContainer}><ReviewScreen /></ContainerProvider>
      </QueryClientProvider></MemoryRouter>);
    const link = await screen.findByRole("link", { name: "Vocabulary review" });
    expect(link.getAttribute("href")).toContain("group_id=notebook");
    expect(link.getAttribute("href")).toContain("question_type=cloze");
    expect(list).not.toHaveBeenCalled();
  });
  it("shows an honest empty state for unapproved banks", async () => {
    const get = vi.fn().mockResolvedValue({ ...catalog, levels: [], bank_hash: null, points: [], topics: [] });
    const post = vi.fn(); mount({ get, post });
    expect(await screen.findByText(/is being prepared/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start" })).not.toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });
  it("uses stored selectors and retries with the same attempt after an unknown network outcome", async () => {
    const get = vi.fn().mockImplementation(async (_path, options) => ({ ...catalog, questions: options ? [question] : [] }));
    const post = vi.fn().mockRejectedValueOnce(new Error("network"))
      .mockImplementation(async (_path, body) => ({ attempt_id: body.attempt_id, question_id: body.question_id,
        is_correct: false, correct_option_id: "b", explanation: "Stored explanation" }));
    mount({ get, post }); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Start" }));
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
