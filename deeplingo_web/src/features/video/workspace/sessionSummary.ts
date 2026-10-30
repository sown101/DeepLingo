import { ApiError } from "../../../lib/api/errors";
import type { Translate } from "../../../i18n/i18n";

// M1 S7: the server's summary of one session in a video, rebuilt from its own practice log.
// Practice only: these counts are never scores.

export interface SummaryPart {
  start_segment_id: string;
  end_segment_id: string;
  start_ms: number;
  end_ms: number;
  segment_count: number;
}

export interface SessionSummary {
  id: string;
  part: SummaryPart;
  dictation_sentences: number;
  dictation_words_right: number;
  dictation_words_total: number;
  dictation_hints: number;
  shadowing_sentences: number;
  questions_answered: number;
  questions_right: number;
  lookups: number;
  looked_up: string[];
  companion_turns: number;
  completed: boolean;
  next_part: SummaryPart | null;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function fail(): never {
  throw new ApiError("parse", null, { message: "Invalid session summary" });
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : fail();
}

function uuid(value: unknown): string {
  return typeof value === "string" && UUID_RE.test(value) ? value : fail();
}

function count(value: unknown): number {
  if (value === undefined) return 0;
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : fail();
}

function part(raw: unknown): SummaryPart {
  const r = record(raw);
  const parsed = {
    start_segment_id: uuid(r.start_segment_id),
    end_segment_id: uuid(r.end_segment_id),
    start_ms: count(r.start_ms),
    end_ms: count(r.end_ms),
    segment_count: count(r.segment_count),
  };
  return parsed.end_ms > parsed.start_ms && parsed.segment_count > 0 ? parsed : fail();
}

// A summary answering another request is never shown for this one.
export function parseSessionSummary(raw: unknown, requestId: string): SessionSummary {
  const r = record(raw);
  const id = uuid(r.id);
  if (id.toLowerCase() !== requestId.toLowerCase() || typeof (r.completed ?? false) !== "boolean") fail();
  const lookedUp = r.looked_up === undefined ? [] : Array.isArray(r.looked_up) ? r.looked_up : fail();
  return {
    id,
    part: part(r.part),
    dictation_sentences: count(r.dictation_sentences),
    dictation_words_right: count(r.dictation_words_right),
    dictation_words_total: count(r.dictation_words_total),
    dictation_hints: count(r.dictation_hints),
    shadowing_sentences: count(r.shadowing_sentences),
    questions_answered: count(r.questions_answered),
    questions_right: count(r.questions_right),
    lookups: count(r.lookups),
    looked_up: lookedUp.map((item) => (typeof item === "string" ? item : fail())).slice(0, 5),
    companion_turns: count(r.companion_turns),
    completed: r.completed === true,
    next_part: r.next_part === null || r.next_part === undefined ? null : part(r.next_part),
  };
}

// One short line per thing practised; nothing for what was not used. English is the default; screens pass their translator.
export function summaryLines(summary: SessionSummary, t: Translate = (text, params) => text.replace(/\{(\w+)\}/g, (m, name: string) => String(params?.[name] ?? m))): string[] {
  const count = (n: number, one: string, many: string) => t(n === 1 ? one : many, { n });
  const lines: string[] = [];
  if (summary.dictation_sentences > 0) {
    const words = summary.dictation_words_total > 0
      ? `, ${t(summary.dictation_words_total === 1 ? "{right} of {total} word right" : "{right} of {total} words right",
        { right: summary.dictation_words_right, total: summary.dictation_words_total })}`
      : "";
    const hints = summary.dictation_hints > 0 ? `, ${count(summary.dictation_hints, "{n} hint", "{n} hints")}` : "";
    lines.push(`${t("Dictation")}: ${count(summary.dictation_sentences, "{n} sentence", "{n} sentences")}${words}${hints}`);
  }
  if (summary.shadowing_sentences > 0) lines.push(`${t("Shadowing")}: ${count(summary.shadowing_sentences, "{n} sentence", "{n} sentences")}`);
  if (summary.questions_answered > 0) {
    lines.push(`${t("Questions")}: ${t("{right} of {answered} right", { right: summary.questions_right, answered: summary.questions_answered })}`);
  }
  if (summary.lookups > 0) {
    lines.push(`${t("Looked up")}: ${summary.looked_up.length > 0 ? summary.looked_up.join(", ") : count(summary.lookups, "{n} word", "{n} words")}`);
  }
  if (summary.companion_turns > 0) lines.push(`${t("Companion")}: ${count(summary.companion_turns, "{n} turn", "{n} turns")}`);
  return lines;
}
