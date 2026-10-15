import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { LearnerSkillState } from "../../lib/api/dto";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SKILLS = ["listening", "reading", "vocabulary", "grammar", "speaking", "pronunciation"] as const;

export function parseSkillStates(raw: unknown): LearnerSkillState[] {
  if (!Array.isArray(raw)) {
    throw new ApiError("parse", null, { message: "Expected skill list" });
  }
  return raw.map((item) => {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    const r = item as Record<string, unknown>;
    const score = r.score;
    const confidence = r.confidence;
    const version = r.version;
    const updatedAt = r.updated_at;
    if (
      typeof r.user_id !== "string" || !UUID_RE.test(r.user_id) ||
      typeof r.language_code !== "string" || !r.language_code ||
      typeof r.skill !== "string" || !(SKILLS as readonly string[]).includes(r.skill) ||
      typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1 ||
      typeof confidence !== "number" || !Number.isFinite(confidence) || confidence < 0 || confidence > 1 ||
      typeof r.sample_count !== "number" || !Number.isSafeInteger(r.sample_count) || r.sample_count < 0 ||
      typeof version !== "number" || !Number.isSafeInteger(version) || version < 0 ||
      (updatedAt !== null && typeof updatedAt !== "string")
    ) {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    return {
      user_id: r.user_id,
      language_code: r.language_code,
      skill: r.skill as LearnerSkillState["skill"],
      score,
      confidence,
      sample_count: r.sample_count,
      version,
      updated_at: updatedAt,
    };
  });
}

export class ProgressApi {
  constructor(private readonly client: ApiClient) {}

  async loadSkills(): Promise<LearnerSkillState[]> {
    return parseSkillStates(await this.client.get<unknown>("/learner/me/skills"));
  }

  async loadActivityCalendar(days = 84): Promise<ActivityCalendar> {
    return parseActivityCalendar(
      await this.client.get<unknown>("/learner/me/activity-calendar", {
        query: { days: String(days), utc_offset_minutes: String(localUtcOffsetMinutes()) },
      }),
    );
  }

  async loadMasterySummary(strongest = 5): Promise<MasterySummary> {
    return parseMasterySummary(
      await this.client.get<unknown>("/learner/me/mastery-summary", { query: { strongest: String(strongest) } }),
    );
  }
}

// --- Practice calendar and mastery summary (read-only server projections) ---

export interface ActivityDay {
  date: string;
  attempts: number;
}

export interface ActivityCalendar {
  days: ActivityDay[];
  active_days: number;
  current_streak_days: number;
}

const MASTERY_STATES = ["unknown", "introduced", "familiar", "understood", "weak", "mastered"] as const;
export type MasteryState = (typeof MASTERY_STATES)[number];

export interface MasterySummary {
  total_concepts: number;
  assessed_concepts: number;
  by_state: { state: MasteryState; count: number }[];
  strongest: { concept_id: string; text: string; language_code: string; overall: number }[];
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

export function parseMasterySummary(raw: unknown): MasterySummary {
  const r = record(raw, "Invalid mastery summary");
  if (!Array.isArray(r.by_state) || !Array.isArray(r.strongest)) {
    throw new ApiError("parse", null, { message: "Invalid mastery summary lists" });
  }
  const total = count(r.total_concepts, "Invalid concept total");
  const assessed = count(r.assessed_concepts, "Invalid assessed total");
  const byState = r.by_state.map((item) => {
    const s = record(item, "Invalid mastery state count");
    if (typeof s.state !== "string" || !(MASTERY_STATES as readonly string[]).includes(s.state)) {
      throw new ApiError("parse", null, { message: "Unsupported mastery state" });
    }
    return { state: s.state as MasteryState, count: count(s.count, "Invalid mastery state count") };
  });
  const strongest = r.strongest.map((item) => {
    const c = record(item, "Invalid strong concept");
    const overall = c.overall;
    if (
      typeof c.concept_id !== "string" || !UUID_RE.test(c.concept_id) ||
      typeof c.text !== "string" || !c.text ||
      typeof c.language_code !== "string" || !c.language_code ||
      typeof overall !== "number" || !Number.isFinite(overall) || overall < 0 || overall > 1
    ) {
      throw new ApiError("parse", null, { message: "Invalid strong concept" });
    }
    return { concept_id: c.concept_id, text: c.text, language_code: c.language_code, overall };
  });
  if (byState.reduce((sum, s) => sum + s.count, 0) !== total || assessed > total) {
    throw new ApiError("parse", null, { message: "Inconsistent mastery summary" });
  }
  return { total_concepts: total, assessed_concepts: assessed, by_state: byState, strongest };
}

/** Minutes east of UTC for the browser, used only to bucket days for display. */
export function localUtcOffsetMinutes(): number {
  return -new Date().getTimezoneOffset();
}
