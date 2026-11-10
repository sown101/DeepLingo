import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ProgressScreen } from "./ProgressScreen";

function mount(days: unknown[]) {
  const container = {
    onboarding: { loadProfile: vi.fn(async () => ({ learning_language: "en", support_language: "vi" })) },
    progress: {
      loadActivityCalendar: vi.fn(async () => ({ days: [], active_days: 7, current_streak_days: 3 })),
      loadPronunciation: vi.fn(async () => ({ days, weak_words: ["airport"] })),
    },
    words: { list: vi.fn(async () => ({ words: [{ saved: true, rung: 0 }, { saved: true, rung: 3 }, { saved: true, rung: 4 }, { saved: false, rung: 4 }] })) },
  };
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <ContainerProvider container={container as unknown as AppContainer}><ProgressScreen /></ContainerProvider>
  </QueryClientProvider></MemoryRouter>);
}

const DAYS = [
  { date: "2026-10-20", pronunciation: 60, accuracy: 70, fluency: 50, sessions: 1 },
  { date: "2026-10-31", pronunciation: 82.4, accuracy: 85, fluency: 78, sessions: 2 },
];

it("leads with the learner's numbers and counts only saved words", async () => {
  mount(DAYS);
  const streak = (await screen.findByText("Current streak")).parentElement!;
  expect(await within(streak).findByText("3")).toBeInTheDocument();
  expect(within(screen.getByText("Days practised").parentElement!).getByText("0 of 365 days")).toBeInTheDocument();
  const words = screen.getByRole("region", { name: "Words" });
  expect(await within(words).findByText("3")).toBeInTheDocument();
  expect(within(within(words).getByText("Used independently").parentElement!).getByText("1")).toBeInTheDocument();
  expect(await screen.findAllByText("82")).toHaveLength(2); // the latest score and the table
  expect(screen.getByText("airport")).toBeInTheDocument();
});

it("narrows the heatmap and the facts to the chosen period", async () => {
  mount(DAYS);
  expect(await screen.findByText("0 of 365 days")).toBeInTheDocument();
  expect(document.querySelectorAll(".act-heatmap__grid .act-cell")).toHaveLength(53 * 7);
  fireEvent.click(screen.getByRole("button", { name: "1 month" }));
  expect(screen.getByText("0 of 30 days")).toBeInTheDocument();
  expect(document.querySelectorAll(".act-heatmap__grid .act-cell")).toHaveLength(5 * 7);
  expect(screen.getByRole("button", { name: "1 month" })).toHaveAttribute("aria-pressed", "true");
});

it("keeps every pronunciation score readable without the chart and shows a day on hover", async () => {
  mount(DAYS);
  const table = await screen.findByRole("table", { name: "Pronunciation scores by day" });
  expect(within(table).getByText("2026-10-20")).toBeInTheDocument();
  const plot = document.querySelector(".progress-plot")!;
  fireEvent.pointerMove(plot, { clientX: 0 });
  expect(document.querySelector(".progress-tip")).toHaveTextContent("20/10");
  fireEvent.pointerLeave(plot);
  expect(document.querySelector(".progress-tip")).toBeNull();
});

it("invites the learner to speak when there are no scores", async () => {
  mount([]);
  expect(await screen.findByText("Speak with Tata to see your pronunciation here.")).toBeInTheDocument();
});
