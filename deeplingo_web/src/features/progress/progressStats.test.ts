import { describe, expect, it } from "vitest";
import { parseActivityCalendar, parseMasterySummary } from "./progressApi";
import { parseReviewForecast } from "../review/reviewModels";

const ID = "11111111-1111-1111-1111-111111111111";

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

describe("mastery summary decoder", () => {
  const ok = {
    total_concepts: 3,
    assessed_concepts: 2,
    by_state: [
      { state: "familiar", count: 2 },
      { state: "mastered", count: 1 },
    ],
    strongest: [{ concept_id: ID, text: "你好", language_code: "zh", overall: 0.9 }],
  };

  it("accepts stored states and strongest words", () => {
    expect(parseMasterySummary(ok).strongest[0].text).toBe("你好");
  });

  it("rejects unsupported states, bad scores and inconsistent totals", () => {
    expect(() => parseMasterySummary({ ...ok, by_state: [{ state: "genius", count: 3 }] })).toThrow();
    expect(() => parseMasterySummary({ ...ok, total_concepts: 9 })).toThrow();
    expect(() => parseMasterySummary({ ...ok, assessed_concepts: 5 })).toThrow();
    expect(() =>
      parseMasterySummary({ ...ok, strongest: [{ concept_id: ID, text: "x", language_code: "zh", overall: 1.5 }] }),
    ).toThrow();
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
