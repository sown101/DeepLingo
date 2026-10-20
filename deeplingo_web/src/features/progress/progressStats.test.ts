import { describe, expect, it } from "vitest";
import { parseActivityCalendar } from "./progressApi";
import { parseReviewForecast } from "../review/reviewModels";

describe("activity calendar decoder", () => {
  const ok = {
    days: [
      { date: "2026-10-13", attempts: 0 },
      { date: "2026-10-14", attempts: 3 },
    ],
    active_days: 1,
    current_streak_days: 1,
    utc_offset_minutes: 420,
  };

  it("accepts a consistent server calendar", () => {
    expect(parseActivityCalendar(ok).current_streak_days).toBe(1);
  });

  it("rejects malformed or inconsistent calendars", () => {
    expect(() => parseActivityCalendar({ ...ok, active_days: 2 })).toThrow();
    expect(() => parseActivityCalendar({ ...ok, current_streak_days: 9 })).toThrow();
    expect(() => parseActivityCalendar({ ...ok, days: [{ date: "yesterday", attempts: 1 }] })).toThrow();
    expect(() => parseActivityCalendar({ ...ok, days: [{ date: "2026-10-14", attempts: -1 }] })).toThrow();
    expect(() => parseActivityCalendar(null)).toThrow();
  });
});

describe("review forecast decoder", () => {
  const ok = {
    due_now: 2,
    days: [{ date: "2026-10-14", due: 2 }],
    due_now_by_mode: [{ review_mode: "audio_to_text", due: 2 }],
    utc_offset_minutes: 0,
  };

  it("accepts a consistent forecast", () => {
    expect(parseReviewForecast(ok).due_now).toBe(2);
  });

  it("rejects unknown modes and inconsistent counts", () => {
    expect(() => parseReviewForecast({ ...ok, due_now_by_mode: [{ review_mode: "fsrs", due: 2 }] })).toThrow();
    expect(() => parseReviewForecast({ ...ok, due_now: 5 })).toThrow();
    expect(() => parseReviewForecast({ ...ok, days: [{ date: "2026/10/14", due: 1 }] })).toThrow();
  });
});
