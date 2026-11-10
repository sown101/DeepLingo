import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { HomeEvidence } from "./HomeEvidence";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 31, 12));
});
afterEach(() => vi.useRealTimers());

function mount(fail = false, calendarFailed = false) {
  const retry = vi.fn();
  const list = vi.fn(async () => {
    if (fail) throw new Error("private provider detail");
    return { words: [
      { conceptId: "1", text: "airport", languageCode: "en", saved: true, status: "active", nextReviewAt: "2026-10-30T00:00:00Z" },
      { conceptId: "2", text: "itinerary", languageCode: "en", saved: true, status: "active", nextReviewAt: "2026-10-31T00:00:00Z" },
      { conceptId: "3", text: "delay", languageCode: "en", saved: true, status: "active", nextReviewAt: "2026-10-20T00:00:00Z" },
      { conceptId: "4", text: "paused", languageCode: "en", saved: true, status: "suspended", nextReviewAt: "2026-10-20T00:00:00Z" },
      { conceptId: "5", text: "lookup only", languageCode: "en", saved: false, status: "active", nextReviewAt: "2026-10-20T00:00:00Z" },
      { conceptId: "6", text: "later", languageCode: "en", saved: true, status: "active", nextReviewAt: "2026-12-01T00:00:00Z" },
    ], summary: null };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ words: { list } } as unknown as AppContainer}>
      <MemoryRouter><HomeEvidence languageCode="en" calendarFailed={calendarFailed} retryCalendar={retry} calendar={{
        days: [{ date: "2026-10-25", attempts: 100 }, { date: "2026-10-26", attempts: 2 }, { date: "2026-10-31", attempts: 5 }],
        active_days: 3, current_streak_days: 1,
      }} /></MemoryRouter>
    </ContainerProvider>
  </QueryClientProvider>);
  return { list, retry };
}

describe("Home design evidence", () => {
  it("draws 13 weeks of real attempts as a heatmap", async () => {
    mount();
    expect(screen.getByRole("img")).toHaveAccessibleName("107 practice attempts in the last 13 weeks");
    expect(document.querySelectorAll(".home-heatmap-week")).toHaveLength(13);
    expect(document.querySelector('[title="2026-10-25: 100"]')).toHaveClass("level-4");
    expect(document.querySelector('[title="2026-10-26: 2"]')).toHaveClass("level-1");
    // Streak and practice days come from the server; attempts are the sum of the days shown.
    expect(screen.getByText("Day streak").previousSibling).toHaveTextContent("1");
    expect(screen.getByText("Practice days").previousSibling).toHaveTextContent("3");
    expect(screen.getByText("Attempts").previousSibling).toHaveTextContent("107");
    await screen.findByText("3 words to review today");
  });

  it("lists only saved active words that are due, longest overdue first, and opens review", async () => {
    const { list } = mount();
    await screen.findByText("3 words to review today");
    expect([...document.querySelectorAll(".home-due-list strong")].map(chip => chip.textContent)).toEqual(["delay", "airport", "itinerary"]);
    expect(screen.queryByText("paused")).not.toBeInTheDocument();
    expect(screen.getByText("11 days overdue")).toBeInTheDocument();
    expect(screen.getByText("Due today")).toBeInTheDocument();
    expect(screen.queryByText("later")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review now" })).toHaveAttribute("href", "/review/quick");
    expect(list).toHaveBeenCalledWith("en");
  });

  it("isolates secondary failures and offers retry without exposing private errors", async () => {
    const { retry } = mount(true, true);
    expect(await screen.findByText("Your words could not be loaded.")).toBeInTheDocument();
    expect(screen.getByText("Your activity could not be loaded.")).toBeInTheDocument();
    expect(screen.queryByText("private provider detail")).not.toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Retry" })[0]);
    expect(retry).toHaveBeenCalledTimes(1);
  });
});
