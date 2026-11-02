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
      { conceptId: "1", text: "airport", languageCode: "en", saved: true, status: "active", rung: 4 },
      { conceptId: "2", text: "itinerary", languageCode: "en", saved: true, status: "active", rung: 3 },
      { conceptId: "3", text: "delay", languageCode: "en", saved: true, status: "active", rung: 0 },
      { conceptId: "4", text: "paused", languageCode: "en", saved: true, status: "suspended", rung: 5 },
      { conceptId: "5", text: "lookup only", languageCode: "en", saved: false, status: "active", rung: 0 },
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
  it("shows this week's actual attempts, excluding the previous Sunday, without inventing minutes", async () => {
    mount();
    expect(screen.getByText("7 practice attempts this week.")).toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAccessibleName(/Monday: 2.*Saturday: 5/);
    expect(screen.queryByText(/minutes per day/i)).not.toBeInTheDocument();
    await screen.findByRole("link", { name: "airport — Used independently" });
  });

  it("uses real rungs and excludes paused and unsaved words, with working notebook links", async () => {
    const { list } = mount();
    expect(await screen.findByRole("link", { name: "airport — Used independently" })).toHaveAttribute("href", "/words");
    expect(screen.getByRole("link", { name: "itinerary — Used with support" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "delay — Not yet used" })).toBeInTheDocument();
    expect(screen.queryByText("paused")).not.toBeInTheDocument();
    expect(screen.queryByText("lookup only")).not.toBeInTheDocument();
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
