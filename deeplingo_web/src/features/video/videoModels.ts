import { ApiError } from "../../lib/api/errors";
import type {
  ConceptInteractionView,
  LearningObjectOccurrenceView,
  PlayableVideo,
  TranscriptSegmentView,
  VideoTranscriptView,
} from "../../lib/api/dto";

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const YOUTUBE_ID = /^[A-Za-z0-9_-]{11}$/;

export function parsePlayableVideo(raw: unknown): PlayableVideo {
  const r = object(raw, "Invalid playback response");
  if (r.provider !== "youtube") {
    throw new ApiError("parse", null, { message: "Unsupported media" });
  }
  const id = str(r.external_video_id, "external_video_id");
  if (!YOUTUBE_ID.test(id)) {
    throw new ApiError("parse", null, { message: "Unsupported media" });
  }
  return {
    library_item_id: uuid(r.library_item_id),
    video_id: uuid(r.video_id),
    provider: "youtube",
    external_video_id: id,
    title: str(r.title, "title"),
    language_code: str(r.language_code, "language_code"),
    duration_ms: intOrNull(r.duration_ms, 0),
  };
}

export function parseVideoTranscriptView(raw: unknown): VideoTranscriptView {
  const r = object(raw, "Invalid transcript response");
  const rawSegments = r.segments;
  if (!Array.isArray(rawSegments) || rawSegments.length === 0) {
    throw new ApiError("parse", null, { message: "Transcript unavailable" });
  }
  const segments: TranscriptSegmentView[] = [];
  for (const item of rawSegments) {
    const parsed = parseSegment(item);
    if (parsed) segments.push(parsed);
  }
  if (segments.length === 0) {
    throw new ApiError("parse", null, { message: "Transcript unavailable" });
  }
  segments.sort((a, b) => (a.start_ms !== b.start_ms ? a.start_ms - b.start_ms : a.sequence - b.sequence));
  const ids = new Set(segments.map((s) => s.segment_id));
  if (ids.size !== segments.length) {
    throw new ApiError("parse", null, { message: "Duplicate segment identity" });
  }
  const translationLanguage =
    typeof r.translation_language_code === "string" ? r.translation_language_code : null;
  return {
    library_item_id: uuid(r.library_item_id),
    language_code: str(r.language_code, "language_code"),
    translation_language_code: translationLanguage,
    segments,
  };
}

export function parseSegment(raw: unknown): TranscriptSegmentView | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const start = r.start_ms;
  const end = r.end_ms;
  const sequence = r.sequence;
  const text = r.text;
  if (
    typeof start !== "number" || !Number.isInteger(start) || start < 0 ||
    typeof end !== "number" || !Number.isInteger(end) || end <= start ||
    typeof sequence !== "number" || !Number.isInteger(sequence) || sequence < 1 ||
    typeof text !== "string" || text.trim().length === 0
  ) {
    return null;
  }
  const codepointCount = [...text].length;
  const occurrences: LearningObjectOccurrenceView[] = [];
  if (Array.isArray(r.learning_objects)) {
    for (const rawOccurrence of r.learning_objects) {
      const occurrence = parseOccurrence(rawOccurrence, codepointCount);
      if (occurrence) occurrences.push(occurrence);
    }
  }
  occurrences.sort(compareOccurrences);
  return {
    segment_id: uuid(r.segment_id),
    sequence,
    text,
    start_ms: start,
    end_ms: end,
    translation: parseTranslation(r.translation),
    romanizations: parseRomanizations(r.romanizations),
    learning_objects: occurrences,
  };
}

function parseOccurrence(raw: unknown, codepointCount: number): LearningObjectOccurrenceView | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const start = r.start_codepoint;
  const end = r.end_codepoint;
  const id = r.learning_object_id;
  if (
    typeof start !== "number" || !Number.isInteger(start) || start < 0 ||
    typeof end !== "number" || !Number.isInteger(end) || end <= start ||
    typeof id !== "string" || !UUID_RE.test(id)
  ) {
    return null;
  }
  if (end > codepointCount) return null;
  return { learning_object_id: id, start_codepoint: start, end_codepoint: end };
}

function compareOccurrences(a: LearningObjectOccurrenceView, b: LearningObjectOccurrenceView): number {
  if (a.start_codepoint !== b.start_codepoint) return a.start_codepoint - b.start_codepoint;
  if (a.end_codepoint !== b.end_codepoint) return a.end_codepoint - b.end_codepoint;
  return a.learning_object_id < b.learning_object_id ? -1 : 1;
}

function parseTranslation(value: unknown): TranscriptSegmentView["translation"] {
  if (!value || typeof value !== "object") return null;
  const r = value as Record<string, unknown>;
  if (typeof r.language_code !== "string" || typeof r.text !== "string" || r.text.length === 0) {
    return null;
  }
  return { language_code: r.language_code, text: r.text };
}

function parseRomanizations(value: unknown): TranscriptSegmentView["romanizations"] {
  if (!Array.isArray(value)) return [];
  const result: TranscriptSegmentView["romanizations"] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const r = item as Record<string, unknown>;
    if (typeof r.system !== "string" || typeof r.text !== "string" || r.text.length === 0) continue;
    result.push({ system: r.system, text: r.text });
  }
  return result;
}

export function parseConceptInteractionView(raw: unknown): ConceptInteractionView {
  const r = object(raw, "Invalid concept response");
  const source = str(r.source_segment_text, "source_segment_text");
  const occurrence = str(r.occurrence_text, "occurrence_text");
  const start = r.start_codepoint;
  const end = r.end_codepoint;
  if (
    typeof start !== "number" || !Number.isInteger(start) || start < 0 ||
    typeof end !== "number" || !Number.isInteger(end) ||
    end <= start || end > [...source].length
  ) {
    throw new ApiError("parse", null, { message: "Invalid concept occurrence" });
  }
  const sliced = [...source].slice(start, end).join("");
  if (sliced !== occurrence) {
    throw new ApiError("parse", null, { message: "Invalid concept occurrence" });
  }
  const explanation =
    typeof r.explanation === "string" && r.explanation.trim().length > 0 ? r.explanation : null;
  return {
    library_item_id: uuid(r.library_item_id),
    learning_object_id: uuid(r.learning_object_id),
    expression: str(r.expression, "expression"),
    occurrence_text: occurrence,
    source_segment_text: source,
    start_codepoint: start,
    end_codepoint: end,
    learning_language_code: str(r.learning_language_code, "learning_language_code"),
    support_language_code: str(r.support_language_code, "support_language_code"),
    contextual_meaning: str(r.contextual_meaning, "contextual_meaning"),
    explanation,
  };
}

function object(value: unknown, message: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError("parse", null, { message });
  }
  return value as Record<string, unknown>;
}

function str(value: unknown, key: string): string {
  if (typeof value !== "string" || value.trim().length === 0) {
    throw new ApiError("parse", null, { message: `Invalid ${key}` });
  }
  return value;
}

function uuid(value: unknown): string {
  const v = str(value, "uuid");
  if (!UUID_RE.test(v)) throw new ApiError("parse", null, { message: "Invalid uuid" });
  return v;
}

function intOrNull(value: unknown, min: number): number | null {
  if (typeof value === "number" && Number.isInteger(value) && value >= min) return value;
  return null;
}
