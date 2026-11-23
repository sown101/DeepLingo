import { ApiError } from "../../lib/api/errors";

/** The evaluation of a finished speaking session by six criteria, each 1-5 (owner 2026-11-23). */
export type EvaluationStatus = "pending" | "completed" | "failed" | "too_short" | "unavailable";
export interface EvaluationReference { session_id: string; status: EvaluationStatus }
export const CRITERIA = ["pronunciation", "fluency", "grammar", "vocabulary", "interaction", "independence"] as const;
export type Criterion = typeof CRITERIA[number];
/** Measured criteria carry the measured value; judged ones a comment. Null: the session gave too little to judge. */
export interface CriterionResult { score: number; value?: number; comment?: string }
export interface SessionEvaluationView extends EvaluationReference {
  criteria: Record<Criterion, CriterionResult | null> | null;
  summary: string | null;
  next_step: string | null;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const STATUSES = new Set(["pending", "completed", "failed", "too_short", "unavailable"]);
const text = (value: unknown, max: number): string | null =>
  typeof value === "string" && value.trim() && value.length <= max ? value : null;

export function parseEvaluationReference(raw: unknown): EvaluationReference | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  return typeof r.session_id === "string" && UUID.test(r.session_id) && typeof r.status === "string" && STATUSES.has(r.status)
    ? { session_id: r.session_id, status: r.status as EvaluationStatus } : undefined;
}

export function parseSessionEvaluation(raw: unknown): SessionEvaluationView {
  const reference = parseEvaluationReference(raw), r = raw as Record<string, unknown>;
  const fail = (): never => { throw new ApiError("parse", null, { message: "Invalid speaking evaluation" }); };
  if (!reference) return fail();
  if (reference.status !== "completed") return { ...reference, criteria: null, summary: null, next_step: null };
  if (!r.criteria || typeof r.criteria !== "object") return fail();
  const given = r.criteria as Record<string, unknown>;
  const criteria = Object.fromEntries(CRITERIA.map((name) => {
    const value = given[name];
    if (value == null) return [name, null];
    const item = value as Record<string, unknown>;
    if (typeof item !== "object" || typeof item.score !== "number" || !Number.isInteger(item.score)
      || item.score < 1 || item.score > 5) return fail();
    return [name, { score: item.score, ...(typeof item.value === "number" ? { value: item.value } : {}),
      ...(text(item.comment, 240) ? { comment: item.comment as string } : {}) }];
  })) as Record<Criterion, CriterionResult | null>;
  return { ...reference, criteria, summary: text(r.summary, 400), next_step: text(r.next_step, 300) };
}
