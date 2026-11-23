import { render, screen, cleanup } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { SessionEvaluation } from "./SessionEvaluation";
import { parseSessionEvaluation, type EvaluationStatus } from "./sessionEvaluationModels";
import { parseRealtimeEvent } from "./realtimeClient";
import { parseCompanionFeedback } from "./companionModels";

const ID = "11111111-1111-4111-8111-111111111111";
afterEach(() => { cleanup(); });

const COMPLETED = {
  session_id: ID, status: "completed", summary: "You kept the conversation going.", next_step: "Practise the past tense.",
  criteria: {
    pronunciation: { score: 4, value: 82.5 }, fluency: null,
    grammar: { score: 3, comment: "Verb forms slipped a few times." }, vocabulary: { score: 4, comment: "Good topic words." },
    interaction: { score: 5, comment: "You asked questions back." }, independence: { score: 3, value: 0.25 },
  },
};

function mount(get: ReturnType<typeof vi.fn>, status: EvaluationStatus = "pending") {
  const query = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false } } });
  render(<QueryClientProvider client={query}><ContainerProvider container={{ client: { get } } as unknown as AppContainer}>
    <SessionEvaluation evaluation={{ session_id: ID, status }} />
  </ContainerProvider></QueryClientProvider>);
  return query;
}

describe("session evaluation by criteria", () => {
  it("polls while pending, then shows each criterion with its score, the summary and the next step", async () => {
    const get = vi.fn().mockResolvedValueOnce({ session_id: ID, status: "pending" }).mockResolvedValue(COMPLETED);
    const query = mount(get);
    expect(screen.getByRole("status")).toHaveTextContent("Evaluating your session");
    await screen.findByText("You kept the conversation going.", {}, { timeout: 4000 });
    expect(get).toHaveBeenCalledWith(`/learner/me/speaking-evaluations/${ID}`);
    expect(screen.getByLabelText("Grammar: 3 out of 5")).toBeInTheDocument();
    expect(screen.getByText("Verb forms slipped a few times.")).toBeVisible();
    expect(screen.getByText("Average score 82.5/100")).toBeVisible();
    expect(screen.getByText("0.25 help cards per turn")).toBeVisible();
    expect(screen.getByText("Not enough data in this session")).toBeVisible();  // fluency was not measured
    expect(screen.getByText("Practise next: Practise the past tense.")).toBeVisible();
    query.clear();
  });

  it("explains a session too short to evaluate and fetches nothing", () => {
    const get = vi.fn();
    const query = mount(get, "too_short");
    expect(screen.getByText(/too short to evaluate/)).toBeVisible();
    expect(get).not.toHaveBeenCalled();
    query.clear();
  });

  it("shows nothing when the evaluation is unavailable and a failure without numbers", async () => {
    const query = mount(vi.fn(), "unavailable");
    expect(screen.queryByText("Session evaluation")).toBeNull();
    query.clear();
    const failed = mount(vi.fn().mockResolvedValue({ session_id: ID, status: "failed", criteria: null }));
    await screen.findByText(/could not be evaluated/);
    failed.clear();
  });

  it.each([
    { ...COMPLETED, criteria: { ...COMPLETED.criteria, grammar: { score: 7 } } },
    { ...COMPLETED, criteria: null },
    { session_id: "bad", status: "pending" },
  ])("rejects a malformed evaluation", (raw) => {
    expect(() => parseSessionEvaluation(raw)).toThrow();
  });

  it("reads the evaluation reference from the voice ended event and the text finish", () => {
    const ended = parseRealtimeEvent(JSON.stringify({ type: "ended", reason: "learner_ended", follow_ups: [],
      evaluation: { session_id: ID, status: "pending" } }));
    expect(ended).toMatchObject({ type: "ended", evaluation: { session_id: ID, status: "pending" } });
    expect(parseCompanionFeedback({ weak_words: [], evaluation: { session_id: ID, status: "too_short" } }).evaluation)
      .toEqual({ session_id: ID, status: "too_short" });
  });
});
