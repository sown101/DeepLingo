import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { Progress } from "./progressApi";
import { ProgressScreen } from "./ProgressScreen";

const BASE: Progress = {
  language: null, languages: ["en", "zh"],
  streak: { current: 3, longest: 5, active_days: 7 },
  calendar: { days: [], active_days: 7, current_streak_days: 3 },
  cards: [
    { language_code: "en", total: 5, due: 2, new: 1, learning: 1, review: 2, relearning: 1 },
    { language_code: "zh", total: 3, due: 1, new: 1, learning: 0, review: 2, relearning: 0 },
  ],
  accuracy: [{ kind: "choice", attempts: 4, correct: 3, accuracy: 75 }],
  pronunciation: [{ date: "2026-10-20", score: 60, attempts: 1 }, { date: "2026-10-31", score: 82.4, attempts: 2 }],
  grammar: { learned: 2, done_correctly: 1 }, regions_completed: 3, speaking: { sessions: 2, minutes: 4.5 },
};
const CHINESE: Progress = { ...BASE, language: "zh", cards: [BASE.cards[1]], accuracy: [{ kind: "cloze", attempts: 2, correct: 0, accuracy: 0 }],
  streak: { current: 1, longest: 1, active_days: 1 }, calendar: { days: [], active_days: 1, current_streak_days: 1 } };

function mount() {
  const loadProgress = vi.fn(async (language?: string) => language === "zh" ? CHINESE : BASE);
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <ContainerProvider container={{ progress: { loadProgress } } as unknown as AppContainer}><ProgressScreen /></ContainerProvider>
  </QueryClientProvider></MemoryRouter>);
  return loadProgress;
}

it("shows the learner's numbers from the one progress endpoint", async () => {
  const load = mount();
  const streak = (await screen.findByText("Current streak")).parentElement!;
  expect(await within(streak).findByText("3")).toBeInTheDocument();
  expect(load).toHaveBeenCalledWith(undefined);
  const cards = screen.getByRole("region", { name: "Cards" });
  expect(cards.querySelector(".progress-total")).toHaveTextContent("8 cards · 3 due now"); // both decks
  expect(within(within(cards).getByText("Review").parentElement!).getByText("4")).toBeInTheDocument();
  const accuracy = screen.getByRole("region", { name: "Accuracy" });
  expect(within(accuracy).getByText("75%")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "Grammar" })).getByText("2")).toBeInTheDocument();
  expect(await screen.findAllByText("82")).toHaveLength(2); // the latest score and the table
});

it("filters by language and asks the server for that language only", async () => {
  const load = mount();
  await screen.findByText("Current streak");
  const filter = await screen.findByRole("group", { name: "Language" });
  expect(within(filter).getByRole("button", { name: "All languages" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(within(filter).getAllByRole("button")[2]);
  expect(await within(screen.getByRole("region", { name: "Accuracy" })).findByText("0%")).toBeInTheDocument();
  expect(load).toHaveBeenLastCalledWith("zh");
  const cards = screen.getByRole("region", { name: "Cards" });
  expect(cards.querySelector(".progress-total")).toHaveTextContent("3 cards · 1 due now");
  // The filter keeps every language the learner studies.
  expect(within(screen.getByRole("group", { name: "Language" })).getAllByRole("button")).toHaveLength(3);
});

it("narrows the heatmap and the facts to the chosen period", async () => {
  mount();
  expect(await screen.findByText("0 of 365 days")).toBeInTheDocument();
  expect(document.querySelectorAll(".act-heatmap__grid .act-cell")).toHaveLength(53 * 7);
  fireEvent.click(screen.getByRole("button", { name: "1 month" }));
  expect(screen.getByText("0 of 30 days")).toBeInTheDocument();
  expect(document.querySelectorAll(".act-heatmap__grid .act-cell")).toHaveLength(5 * 7);
});

it("keeps every pronunciation score readable without the chart and shows a day on hover", async () => {
  mount();
  const table = await screen.findByRole("table", { name: "Pronunciation scores by day" });
  expect(within(table).getByText("2026-10-20")).toBeInTheDocument();
  const plot = document.querySelector(".progress-plot")!;
  fireEvent.pointerMove(plot, { clientX: 0 });
  expect(document.querySelector(".progress-tip")).toHaveTextContent("20/10");
  fireEvent.pointerLeave(plot);
  expect(document.querySelector(".progress-tip")).toBeNull();
});
