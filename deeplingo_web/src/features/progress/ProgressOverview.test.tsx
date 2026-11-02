import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ProgressOverview } from "./ProgressOverview";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 31, 12));
});
afterEach(() => vi.useRealTimers());

function mount(fail = false, known = true) {
  const load = vi.fn(async () => {
    if (fail) throw new Error("private detail");
    return { days: [{ date: "2026-10-25", attempts: 50 }, { date: "2026-10-26", attempts: 3 }, { date: "2026-10-31", attempts: 5 }], active_days: 3, current_streak_days: 2 };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ progress: { loadActivityCalendar: load } } as unknown as AppContainer}>
      <ProgressOverview independent={known ? 4 : undefined} tracked={known ? 12 : undefined} />
    </ContainerProvider>
  </QueryClientProvider>);
  return load;
}

describe("Progress overview", () => {
  it("groups calendar attempts by local Monday and reports attempts rather than minutes", async () => {
    const load = mount();
    expect(await screen.findByText("8 practice attempts this week.")).toBeVisible();
    expect(screen.getByRole("img")).toHaveAccessibleName(/10\/26\/2026: 8/);
    expect(screen.getByText("4", { exact: true })).toBeVisible();
    expect(screen.getByText("12 tracked words")).toBeVisible();
    expect(load).toHaveBeenCalledWith(49);
    expect(screen.queryByText(/minutes/)).not.toBeInTheDocument();
  });
  it("shows an unknown count rather than zero when word evidence is unavailable", async () => {
    mount(false, false);
    expect(screen.getByText("—")).toBeVisible();
    expect(screen.queryByText(/tracked words/)).not.toBeInTheDocument();
    await screen.findByText("8 practice attempts this week.");
  });
  it("keeps word evidence available when the calendar fails and retries the read", async () => {
    const load = mount(true);
    expect(await screen.findByText("Your activity could not be loaded.")).toBeVisible();
    expect(screen.getByText("4", { exact: true })).toBeVisible();
    expect(screen.queryByText("private detail")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry activity" }));
    expect(load).toHaveBeenCalledTimes(2);
  });
});
