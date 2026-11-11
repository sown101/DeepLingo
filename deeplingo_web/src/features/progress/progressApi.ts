import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";

export class ProgressApi {
  constructor(private readonly client: ApiClient) {}

  async loadActivityCalendar(days = 84): Promise<ActivityCalendar> {
    return parseActivityCalendar(
      await this.client.get<unknown>("/learner/me/activity-calendar", {
        query: { days: String(days), utc_offset_minutes: String(localUtcOffsetMinutes()) },
      }),
    );
  }

  async loadPronunciation(language: string): Promise<PronunciationProgress> {
    const raw = await this.client.get<PronunciationProgress>("/learner/me/progress/pronunciation", { query: { language } });
    if (!Array.isArray(raw?.days) || !Array.isArray(raw?.weak_words)) throw new Error("Invalid pronunciation progress");
    return raw;
  }
}

// --- Practice calendar (read-only server projection) ---

// Completeness and prosody are empty on days before they were kept, and prosody outside English.
export interface PronunciationDay { date: string; pronunciation: number; accuracy: number; fluency: number;
  completeness?: number | null; prosody?: number | null; sessions: number }
export interface PronunciationProgress { days: PronunciationDay[]; weak_words: string[] }

export interface ActivityDay {
  date: string;
  attempts: number;
}

export interface ActivityCalendar {
  days: ActivityDay[];
  active_days: number;
  current_streak_days: number;
}

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function record(raw: unknown, message: string): Record<string, unknown> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new ApiError("parse", null, { message });
  return raw as Record<string, unknown>;
}

function count(value: unknown, message: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new ApiError("parse", null, { message });
  }
  return value;
}

export function parseActivityCalendar(raw: unknown): ActivityCalendar {
  const r = record(raw, "Invalid activity calendar");
  if (!Array.isArray(r.days)) throw new ApiError("parse", null, { message: "Invalid activity calendar days" });
  const days = r.days.map((item) => {
    const d = record(item, "Invalid activity day");
    if (typeof d.date !== "string" || !DATE_RE.test(d.date)) {
      throw new ApiError("parse", null, { message: "Invalid activity day date" });
    }
    return { date: d.date, attempts: count(d.attempts, "Invalid activity day count") };
  });
  const active = count(r.active_days, "Invalid active day count");
  const streak = count(r.current_streak_days, "Invalid streak");
  if (active !== days.filter((d) => d.attempts > 0).length || streak > days.length) {
    throw new ApiError("parse", null, { message: "Inconsistent activity calendar" });
  }
  return { days, active_days: active, current_streak_days: streak };
}

/** Minutes east of UTC for the browser, used only to bucket days for display. */
export function localUtcOffsetMinutes(): number {
  return -new Date().getTimezoneOffset();
}
