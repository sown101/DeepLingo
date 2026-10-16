import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { StudyPlanCard } from "./StudyPlanCard";
import { localDay, parseStudyPlan, planItemPath } from "./planModels";

const ITEM = "11111111-1111-1111-1111-111111111111";
const id = (n: number) => `00000000-0000-0000-0000-00000000000${n}`;

// Mirrors backend StudyPlanView (ADR-021 G1).
const rawPlan = {
  plan_id: id(9),
  day: "2026-10-17",
  language_code: "en",
  intro: "Chào bạn! Hôm nay mình có ba gợi ý nhỏ.",
  items: [
    { id: id(1), kind: "review", status: "open", minutes: 2, reason: "Ôn 4 mục để nhớ lâu hơn.", item_count: 4,
      library_item_id: null, video_title: null, companion_entry: null },
    { id: id(2), kind: "conversation", status: "open", minutes: 5, reason: "Nói về video nhé.", item_count: null,
      library_item_id: ITEM, video_title: "Neil's difficult summer job", companion_entry: "video" },
    { id: id(3), kind: "video_practice", status: "open", minutes: 5, reason: "Làm bài ngắn nhé.", item_count: null,
      library_item_id: ITEM, video_title: "Neil's difficult summer job", companion_entry: null },
  ],
};

describe("study plan parsing", () => {
  it("accepts the backend shape and maps items to existing screens", () => {
    const plan = parseStudyPlan(rawPlan);
    expect(plan.items.map(planItemPath)).toEqual([
      "/review", `/companion?entry=video&item=${ITEM}`, `/library/videos/${ITEM}/practice`,
    ]);
    expect(planItemPath({ ...plan.items[0], kind: "my_words" })).toBe("/words");
    expect(planItemPath({ ...plan.items[0], kind: "add_video" })).toBe("/library");
  });

  it("rejects unknown or inconsistent proposals", () => {
    const item = rawPlan.items[1];
    for (const broken of [
      { ...rawPlan, items: [{ ...item, kind: "grade" }] },
      { ...rawPlan, items: [{ ...item, status: "done" }] },
      { ...rawPlan, items: [{ ...item, companion_entry: null }] },
      { ...rawPlan, items: [{ ...item, library_item_id: null }] },
      { ...rawPlan, items: [{ ...item, library_item_id: "../../admin" }] },
      { ...rawPlan, items: [{ ...rawPlan.items[0], library_item_id: ITEM }] },
      { ...rawPlan, items: [{ ...item, minutes: 0 }] },
      { ...rawPlan, items: [{ ...item, reason: " " }] },
      { ...rawPlan, day: "tomorrow" },
    ]) {
      expect(() => parseStudyPlan(broken)).toThrow(ApiError);
    }
  });

  it("names the plan by the learner's local date", () => {
    expect(localDay(new Date(2026, 0, 5, 23, 30))).toBe("2026-01-05");
  });
});

function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname + location.search}</p>;
}

function mount(plan: object) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <ContainerProvider container={{ plan } as unknown as AppContainer}>
        <MemoryRouter initialEntries={["/home"]}>
          <Routes>
            <Route path="/home" element={<StudyPlanCard />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </ContainerProvider>
    </QueryClientProvider>,
  );
}

describe("StudyPlanCard", () => {
  it("shows today's proposals and opens the chosen screen after recording the choice", async () => {
    const plan = parseStudyPlan(rawPlan);
    const api = {
      today: vi.fn().mockResolvedValue(plan),
      accept: vi.fn().mockResolvedValue({ ...plan.items[1], status: "accepted" }),
      dismiss: vi.fn(),
    };
    mount(api);

    expect(await screen.findByText("Chào bạn! Hôm nay mình có ba gợi ý nhỏ.")).toBeInTheDocument();
    expect(api.today).toHaveBeenCalledWith(localDay());
    expect(screen.getByText("Talk with your companion")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Start" })[1]);
    expect(api.accept).toHaveBeenCalledWith(id(2));
    expect(await screen.findByTestId("where")).toHaveTextContent(`/companion?entry=video&item=${ITEM}`);
  });

  it("still opens the activity when recording the choice fails", async () => {
    const plan = parseStudyPlan(rawPlan);
    mount({ today: vi.fn().mockResolvedValue(plan), accept: vi.fn().mockRejectedValue(new Error("offline")),
      dismiss: vi.fn() });
    await userEvent.click((await screen.findAllByRole("button", { name: "Start" }))[0]);
    expect(await screen.findByTestId("where")).toHaveTextContent("/review");
  });

  it("hides a dismissed proposal", async () => {
    const plan = parseStudyPlan(rawPlan);
    const api = {
      today: vi.fn().mockResolvedValue(plan),
      accept: vi.fn(),
      dismiss: vi.fn().mockResolvedValue({ ...plan.items[0], status: "dismissed" }),
    };
    mount(api);
    await userEvent.click(await screen.findByRole("button", { name: "Not today: Review" }));
    expect(api.dismiss).toHaveBeenCalledWith(id(1));
    await vi.waitFor(() => expect(screen.queryByText("Ôn 4 mục để nhớ lâu hơn.")).not.toBeInTheDocument());
    expect(screen.getByText("Nói về video nhé.")).toBeInTheDocument();
  });

  it("degrades to a retry when the plan cannot load", async () => {
    const api = { today: vi.fn().mockRejectedValue(new ApiError("network", null, { message: "down" })),
      accept: vi.fn(), dismiss: vi.fn() };
    mount(api);
    // The card retries once before giving up.
    expect(await screen.findByText("Your plan is unavailable right now.", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
