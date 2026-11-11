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
  it("draws a year of real attempts with the streak facts and links it to Progress", async () => {
    mount();
    expect(screen.getByRole("img", { name: "107 practice attempts in the last 53 weeks" })).toBeInTheDocument();
    expect(document.querySelectorAll(".act-heatmap__grid .act-cell")).toHaveLength(53 * 7);
    expect(document.querySelector('[title="2026-10-25: 100"]')).toHaveClass("level-4");
    expect(document.querySelector('[title="2026-10-26: 2"]')).toHaveClass("level-1");
    expect(document.querySelector('[title="2026-10-31: 5"]')).toHaveClass("today");
    // The current streak is the server's; the longest run, share of days and average come from the year shown.
    expect(document.querySelector(".act-facts")).toHaveTextContent("Current streak 1 days · Longest 2 days · Practised on 1% of days · Average 36/day");
    expect(screen.getByRole("link", { name: "Open Progress" })).toHaveAttribute("href", "/progress");
    await screen.findByRole("img", { name: /Words to review over the next 7 days/ });
  });

  it("charts the next 7 days of due words, overdue ones counted today, and opens review", async () => {
    const { list } = mount();
    const chart = await screen.findByRole("img", { name: "Words to review over the next 7 days: 3, 0, 0, 0, 0, 0, 0" });
    const today = chart.querySelector(".today")!;
    expect(today).toHaveTextContent("3");
    expect(today).toHaveTextContent("Today");
    // Paused, lookup-only and later words stay out; the first due words show on hover.
    expect(today).toHaveAttribute("title", "airport · itinerary · delay");
    expect(chart.children).toHaveLength(7);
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
