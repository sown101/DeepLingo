import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { parsePlanItem, parseStudyPlan, planItemPath, type PlanItem } from "../plan/planModels";
import { HomeScreen } from "./HomeScreen";

const LIB = "11111111-1111-4111-8111-111111111111";
const item = (id: string, over: Partial<PlanItem> & Pick<PlanItem, "kind">): PlanItem => ({
  id, status: "open", minutes: 5, reason: "Lý do.", item_count: null, library_item_id: null, video_title: null,
  companion_entry: null, ...over,
});
const REVIEW = item("aaaaaaaa-0000-4000-8000-000000000001", { kind: "review", item_count: 7, minutes: 4,
  reason: "7 mục đã đến lúc ôn." });
const WATCH = item("aaaaaaaa-0000-4000-8000-000000000002", { kind: "video_practice", library_item_id: LIB,
  video_title: "Me at the zoo", reason: "Tiếp tục xem video “Me at the zoo” từ chỗ bạn đã dừng." });
const TOPIC = item("aaaaaaaa-0000-4000-8000-000000000003", { kind: "conversation", companion_entry: "home",
  reason: "Chọn một chủ đề rồi nói chuyện với mình." });
const ADD = item("aaaaaaaa-0000-4000-8000-000000000004", { kind: "add_video", minutes: 3, reason: "Thêm một video." });

function Where() {
  return <p data-testid="where">{useLocation().pathname + useLocation().search}</p>;
}

function mount({ items = [REVIEW, WATCH, TOPIC], plan, calendar, yesterday = null }: {
  items?: PlanItem[]; plan?: () => Promise<unknown>; calendar?: () => Promise<unknown>; yesterday?: unknown;
} = {}) {
  const planApi = {
    today: vi.fn(plan ?? (async () => ({ plan_id: "p1", day: "2026-10-29", language_code: "en", intro: "Chào bạn!", items, yesterday }))),
    accept: vi.fn(async (id: string) => ({ ...items.find((entry) => entry.id === id)!, status: "accepted" })),
    dismiss: vi.fn(async (id: string) => ({ ...items.find((entry) => entry.id === id)!, status: "dismissed" })),
  };
  const progress = {
    loadActivityCalendar: vi.fn(calendar ?? (async () => ({ days: [], active_days: 3, current_streak_days: 3, utc_offset_minutes: 0 }))),
  };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ContainerProvider container={{ plan: planApi, progress } as unknown as AppContainer}>
        <MemoryRouter initialEntries={["/home"]}>
          <Routes>
            <Route path="/home" element={<HomeScreen />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </ContainerProvider>
    </QueryClientProvider>,
  );
  return { planApi, progress };
}

describe("Home led by the agent (FR-4.2)", () => {
  it("renders server suggestions without the legacy greeting, speech button, or streak footer", async () => {
    mount();
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByText("Chào bạn!")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Listen to the greeting" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText("Review")).toBeInTheDocument();
    expect(screen.getByText("Watch a video")).toBeInTheDocument();
    expect(screen.getByText("Talk about a topic")).toBeInTheDocument();
    expect(screen.getByText(/7 mục đã đến lúc ôn/)).toBeInTheDocument();
    expect(screen.queryByText("3-day streak")).not.toBeInTheDocument();
    for (const gone of ["Continue learning", "Quick review", "Continue watching", "Talk with your companion"]) {
      expect(screen.queryByText(gone)).not.toBeInTheDocument();
    }
  });

  it("never moves the learner on its own: it records the choice and opens the screen only on Start", async () => {
    const { planApi } = mount();
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByTestId("where")).not.toBeInTheDocument();
    expect(planApi.accept).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Start: Watch a video" }));
    expect(planApi.accept).toHaveBeenCalledWith(WATCH.id);
    expect(await screen.findByTestId("where")).toHaveTextContent(`/library/videos/${LIB}/watch`);
  });

  it("opens a topic conversation and still goes on if the choice cannot be recorded", async () => {
    const { planApi } = mount();
    planApi.accept.mockRejectedValueOnce(new Error("down"));
    await userEvent.click(await screen.findByRole("button", { name: "Start: Talk about a topic" }));
    expect(await screen.findByTestId("where")).toHaveTextContent("/agent?mode=voice&entry=home");
  });

  it("hides a suggestion the learner puts off", async () => {
    const { planApi } = mount();
    await userEvent.click(await screen.findByRole("button", { name: "Not today: Review" }));
    expect(planApi.dismiss).toHaveBeenCalledWith(REVIEW.id);
    await waitFor(() => expect(screen.queryByText("Review")).not.toBeInTheDocument());
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  it("only shows suggestions still open", async () => {
    mount({ items: [{ ...REVIEW, status: "accepted" }, TOPIC] });
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("keeps the design heading and safe retry when the plan cannot load, without the old footer", async () => {
    const { planApi } = mount({ plan: async () => { throw new Error("private detail"); } });
    expect(await screen.findByText("Your suggestions could not be loaded.")).toBeInTheDocument();
    expect(screen.queryByText("private detail")).not.toBeInTheDocument();
    expect(screen.getByText(/Good (morning|afternoon|evening)/)).toBeInTheDocument();
    expect(screen.queryByText("3-day streak")).not.toBeInTheDocument();
    planApi.today.mockResolvedValueOnce({ plan_id: "p1", day: "2026-10-29", language_code: "en", intro: "Chào lại!", items: [TOPIC] });
    await userEvent.click(screen.getByRole("button", { name: "Retry suggestions" }));
    await screen.findByRole("button", { name: "Start: Talk about a topic" });
    expect(screen.queryByText("Chào lại!")).not.toBeInTheDocument();
  });

  it("keeps the suggestions when the streak cannot load", async () => {
    mount({ calendar: async () => { throw new Error("down"); } });
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByText("Chào bạn!")).not.toBeInTheDocument();
    expect(screen.queryByText(/-day streak/)).not.toBeInTheDocument();
  });

  it("omits yesterday's prose even when the API returns speaking counts and words", async () => {
    mount({ yesterday: { sessions: 2, minutes: 7, turns: 9, reuse_words: ["fly", "airport"] } });
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByText("Yesterday you spoke in 2 sessions for 7 minutes.")).not.toBeInTheDocument();
    expect(screen.queryByText("Words to use again: fly, airport")).not.toBeInTheDocument();
  });

  it("says nothing about yesterday when there was no speaking, and one session reads naturally", async () => {
    mount();
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByText(/Yesterday you spoke/)).not.toBeInTheDocument();
  });

  it("omits the old one-session summary as well as an empty reuse-word list", async () => {
    mount({ yesterday: { sessions: 1, minutes: 1, turns: 1, reuse_words: [] } });
    await screen.findByRole("list", { name: "Suggestions for today" });
    expect(screen.queryByText("Yesterday you spoke in 1 session for 1 minute.")).not.toBeInTheDocument();
    expect(screen.queryByText(/Words to use again/)).not.toBeInTheDocument();
  });

  it("says so when everything is decided for today", async () => {
    mount({ items: [] });
    expect(await screen.findByText("You are all set for today.")).toBeInTheDocument();
  });
});

describe("plan models for Home", () => {
  it("opens a video suggestion on Watch, where the old practice page no longer exists", () => {
    expect(planItemPath(WATCH)).toBe(`/library/videos/${LIB}/watch`);
    expect(planItemPath(ADD)).toBe("/library");
    expect(planItemPath(TOPIC)).toBe("/agent?mode=voice&entry=home");
  });

  it("reads yesterday's line and rejects malformed counts or long word lists", () => {
    const base = { plan_id: "p1", day: "2026-10-29", language_code: "en", intro: "Chào!", items: [] };
    const good = parseStudyPlan({ ...base, yesterday: { sessions: 2, minutes: 7, turns: 9, reuse_words: ["fly"] } });
    expect(good.yesterday).toEqual({ sessions: 2, minutes: 7, turns: 9, reuse_words: ["fly"] });
    expect(parseStudyPlan({ ...base, yesterday: null }).yesterday).toBeNull();
    expect(parseStudyPlan(base).yesterday).toBeNull();
    for (const bad of [{ sessions: -1, minutes: 1, turns: 0, reuse_words: [] }, { sessions: "2", minutes: 1, turns: 0, reuse_words: [] },
      { sessions: 1, minutes: 1, turns: 0, reuse_words: "fly" }]) {
      expect(() => parseStudyPlan({ ...base, yesterday: bad })).toThrow();
    }
    const trimmed = parseStudyPlan({ ...base, yesterday: { sessions: 1, minutes: 1, turns: 1, reuse_words: ["a", "", "b".repeat(90), 5, "c", "d", "e", "f", "g", "h"] } });
    expect(trimmed.yesterday?.reuse_words).toEqual(["a", "c", "d", "e", "f", "g"]);
  });

  it("parses a plan and rejects one with a malformed item", () => {
    const raw = { plan_id: "p1", day: "2026-10-29", language_code: "en", intro: "Chào!", items: [
      { ...REVIEW }, { ...TOPIC }] };
    expect(parseStudyPlan(raw).items.map((entry) => entry.kind)).toEqual(["review", "conversation"]);
    expect(() => parseStudyPlan({ ...raw, items: [{ ...REVIEW, kind: "surprise" }] })).toThrow();
    expect(() => parseStudyPlan({ ...raw, intro: "" })).toThrow();
    expect(parsePlanItem({ ...TOPIC }).companion_entry).toBe("home");
  });
});
