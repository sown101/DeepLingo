import { ApiError } from "../../lib/api/errors";
import { parseSessionAnalysis } from "../companion/sessionAnalysisModels";
import type { MyWord } from "../words/wordsModels";

export interface SpeakingHistoryItem {
  sessionId: string;
  languageCode: "en" | "zh";
  libraryItemId: string | null;
  occurredAt: string;
  status: "queued" | "processing" | "projecting" | "completed" | "failed" | "expired";
  targets: { conceptId: string; text: string }[];
  events: { conceptId: string; text: string; kind: "framed_use" | "spontaneous_use" }[];
}
export interface SpeakingHistoryPage { sessions: SpeakingHistoryItem[]; nextCursor: string | null }
export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const pendingAnalysis = (status: string) => ["queued", "processing", "projecting"].includes(status);

function invalid(): never { throw new ApiError("parse", null, { message: "Invalid speaking history" }); }
function record(raw: unknown): Record<string, unknown> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return invalid();
  return raw as Record<string, unknown>;
}

export function parseSpeakingHistory(raw: unknown): SpeakingHistoryPage {
  const page = record(raw);
  if (!Array.isArray(page.sessions) || page.sessions.length > 50
    || !(page.next_cursor === null || (typeof page.next_cursor === "string" && /^[A-Za-z0-9_-]{1,512}$/.test(page.next_cursor)))) return invalid();
  const sessions = page.sessions.map(value => {
    const r = record(value), analysis = parseSessionAnalysis(r);
    if (analysis.status === "unavailable" || (r.language_code !== "en" && r.language_code !== "zh")
      || !(r.library_item_id === null || (typeof r.library_item_id === "string" && UUID.test(r.library_item_id)))
      || typeof r.occurred_at !== "string" || r.occurred_at.length > 64
      || !/^\d{4}-\d{2}-\d{2}T.+(?:Z|[+-]\d{2}:\d{2})$/.test(r.occurred_at) || !Number.isFinite(Date.parse(r.occurred_at))
      || !Array.isArray(r.targets) || r.targets.length > 12) return invalid();
    const targets = r.targets.map(value => {
      const target = record(value);
      if (typeof target.concept_id !== "string" || !UUID.test(target.concept_id)
        || typeof target.text !== "string" || !target.text.trim() || target.text.length > 120) return invalid();
      return { conceptId: target.concept_id, text: target.text };
    });
    const ids = new Set(targets.map(x => x.conceptId));
    if (ids.size !== targets.length || new Set(analysis.events.map(x => x.concept_id)).size !== analysis.events.length
      || analysis.events.some(x => !ids.has(x.concept_id) || x.text.length > 120)
      || (analysis.status !== "completed" && analysis.events.length > 0)) return invalid();
    return { sessionId: analysis.session_id, languageCode: r.language_code, libraryItemId: r.library_item_id,
      occurredAt: r.occurred_at, status: analysis.status, targets,
      events: analysis.events.map(x => ({ conceptId: x.concept_id, text: x.text, kind: x.kind })) } as SpeakingHistoryItem;
  });
  if (new Set(sessions.map(x => x.sessionId)).size !== sessions.length) return invalid();
  return { sessions, nextCursor: page.next_cursor as string | null };
}

export function wordProgress(words: MyWord[], now = Date.now()) {
  const stages = Array.from({ length: 6 }, (_, rung) => words.filter(word => word.rung === rung).length);
  const due = words.filter(word => (word.status === "active" || word.status === "known")
    && word.nextReviewAt !== null && Date.parse(word.nextReviewAt) <= now);
  // Describes current server stages only; this does not rank, activate or re-assess a learner's words.
  const toPractise = words.filter(word => word.saved && (word.status === "active" || word.status === "backlog") && word.rung < 4);
  return { stages, due, toPractise };
}
