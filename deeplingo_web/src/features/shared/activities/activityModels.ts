import { ApiError } from "../../../lib/api/errors";
import type {
  ActivityType,
  AudioExecutionPayload,
  ClozeExecution,
  DictationExecution,
  McqContext,
  McqExecution,
  SentenceBuildExecution,
  TranslationExecution,
} from "../../../lib/api/dto";

export type ActivityAnswer = { selected_option: number } | { text: string };

export interface ParsedActivity {
  sessionActivityId: string;
  activityType: ActivityType | "unknown";
  languageCode: string;
  learningObjectId: string | null;
  payload:
    | { kind: "mcq"; execution: McqExecution }
    | { kind: "cloze"; execution: ClozeExecution }
    | { kind: "dictation"; execution: DictationExecution }
    | { kind: "translation"; execution: TranslationExecution }
    | { kind: "sentence_build"; execution: SentenceBuildExecution }
    | { kind: "unknown" };
}

export interface AttemptReceipt {
  attemptId: string;
}

export interface AssessmentFeedback {
  status: "assessed" | "unassessed";
  outcome: "correct" | "incorrect" | "partial" | "uncertain";
  correct: boolean | null;
  score: number | null;
  feedbackText: string | null;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const YOUTUBE_ID_RE = /^[A-Za-z0-9_-]{11}$/;
const BACKEND_ACTIVITY_TYPES = [
  "watch", "notice", "mcq", "cloze", "dictation", "recall", "translation",
  "sentence_build", "speaking", "shadowing", "roleplay", "review",
] as const;

export function parseActivityResult(raw: unknown): ParsedActivity | null {
  if (raw === null || raw === undefined) return null;
  const result = objectOf(raw);
  if (!result || result.status !== "ready" || !objectOf(result.activity)) {
    throw new ApiError("parse", null, { message: "Invalid activity execution response" });
  }
  // Nullable fields may be absent: /video-learning-sessions/{id}/next is served with
  // response_model_exclude_none, so a null reason or learning_object_id is omitted.
  // A present value is still validated strictly.
  if (
    (result.reason != null && typeof result.reason !== "string") ||
    !objectOf(result.metadata)
  ) {
    throw new ApiError("parse", null, { message: "Invalid activity execution response" });
  }
  const a = result.activity as Record<string, unknown>;
  const id = typeof a.session_activity_id === "string" ? a.session_activity_id : "";
  const language = typeof a.language_code === "string" ? a.language_code : "";
  const type = a.activity_type;
  if (
    !UUID_RE.test(id) || !language.trim() ||
    typeof type !== "string" || !(BACKEND_ACTIVITY_TYPES as readonly string[]).includes(type) ||
    (a.learning_object_id != null && (typeof a.learning_object_id !== "string" || !UUID_RE.test(a.learning_object_id))) ||
    !objectOf(a.execution)
  ) {
    throw new ApiError("parse", null, { message: "Invalid activity execution response" });
  }
  const learningObjectId = typeof a.learning_object_id === "string" ? a.learning_object_id : null;
  const execution = a.execution;
  const base = { sessionActivityId: id, activityType: type as ActivityType, languageCode: language, learningObjectId };
  switch (type) {
    case "mcq": {
      const e = objectOf(execution);
      if (
        e &&
        typeof e.question === "string" && e.question.trim() &&
        Array.isArray(e.options) &&
        e.options.length === 4 &&
        e.options.every((o) => typeof o === "string" && o.trim())
      ) {
        return {
          ...base,
          activityType: "mcq",
          payload: {
            kind: "mcq",
            execution: { question: e.question, options: e.options as string[], context: parseMcqContext(e.context) },
          },
        };
      }
      throw new ApiError("parse", null, { message: "Invalid MCQ execution" });
    }
    case "cloze": {
      const e = objectOf(execution);
      if (e && typeof e.cloze_text === "string" && e.cloze_text.length > 0) {
        return { ...base, activityType: "cloze", payload: { kind: "cloze", execution: { cloze_text: e.cloze_text } } };
      }
      throw new ApiError("parse", null, { message: "Invalid cloze execution" });
    }
    case "dictation": {
      const e = objectOf(execution);
      const audio = e ? parseAudioPayload(e.audio) : null;
      if (
        e && audio &&
        typeof e.start_ms === "number" && Number.isSafeInteger(e.start_ms) && e.start_ms >= 0 &&
        typeof e.end_ms === "number" && Number.isSafeInteger(e.end_ms) && e.end_ms > e.start_ms &&
        typeof e.prompt === "string" && e.prompt.trim()
      ) {
        return {
          ...base,
          activityType: "dictation",
          payload: {
            kind: "dictation",
            execution: {
              audio,
              start_ms: e.start_ms,
              end_ms: e.end_ms,
              prompt: e.prompt,
            },
          },
        };
      }
      throw new ApiError("parse", null, { message: "Invalid dictation execution" });
    }
    case "translation": {
      const e = objectOf(execution);
      if (
        e &&
        typeof e.instruction === "string" && e.instruction.trim() &&
        typeof e.source_text === "string" && e.source_text.trim() &&
        typeof e.target_text === "string" && e.target_text.trim() &&
        e.source_text.includes(e.target_text) &&
        typeof e.response_language === "string" && e.response_language.trim()
      ) {
        return {
          ...base,
          activityType: "translation",
          payload: {
            kind: "translation",
            execution: {
              instruction: e.instruction,
              source_text: e.source_text,
              target_text: e.target_text,
              response_language: e.response_language,
            },
          },
        };
      }
      throw new ApiError("parse", null, { message: "Invalid translation execution" });
    }
    case "sentence_build": {
      const e = objectOf(execution);
      if (
        e &&
        typeof e.instruction === "string" && e.instruction.trim() &&
        typeof e.target_expression === "string" && e.target_expression.trim() &&
        typeof e.meaning_hint === "string" && e.meaning_hint.trim() &&
        typeof e.response_language === "string" && e.response_language.trim()
      ) {
        return {
          ...base,
          activityType: "sentence_build",
          payload: {
            kind: "sentence_build",
            execution: {
              instruction: e.instruction,
              target_expression: e.target_expression,
              meaning_hint: e.meaning_hint,
              response_language: e.response_language,
            },
          },
        };
      }
      throw new ApiError("parse", null, { message: "Invalid sentence-build execution" });
    }
    default:
      return { ...base, activityType: "unknown", payload: { kind: "unknown" } };
  }
}

export function parseAudioPayload(raw: unknown): AudioExecutionPayload | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (
    r.kind !== "source_media_window" ||
    r.provider !== "youtube" ||
    typeof r.external_video_id !== "string" || !YOUTUBE_ID_RE.test(r.external_video_id) ||
    typeof r.start_ms !== "number" || !Number.isSafeInteger(r.start_ms) || r.start_ms < 0 ||
    typeof r.end_ms !== "number" || !Number.isSafeInteger(r.end_ms) || r.end_ms <= r.start_ms ||
    (r.watch_url !== null && typeof r.watch_url !== "string")
  ) {
    return null;
  }
  return {
    kind: "source_media_window",
    provider: r.provider,
    external_video_id: r.external_video_id,
    start_ms: r.start_ms,
    end_ms: r.end_ms,
    watch_url: r.watch_url as string | null,
  };
}

export function parseAttemptReceipt(raw: unknown): AttemptReceipt {
  if (!raw || typeof raw !== "object") {
    throw new ApiError("parse", null, { message: "Invalid attempt receipt" });
  }
  const r = raw as Record<string, unknown>;
  if (r.status !== "submitted" || !r.attempt || typeof r.attempt !== "object") {
    throw new ApiError("parse", null, { message: "Invalid attempt receipt" });
  }
  const attempt = r.attempt as Record<string, unknown>;
  if (typeof attempt.attempt_id !== "string" || !UUID_RE.test(attempt.attempt_id)) {
    throw new ApiError("parse", null, { message: "Invalid attempt receipt" });
  }
  return { attemptId: attempt.attempt_id };
}

export function parseAssessmentFeedback(raw: unknown): AssessmentFeedback {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new ApiError("parse", null, { message: "Invalid assessment feedback" });
  }
  const r = raw as Record<string, unknown>;
  const status = r.status;
  const outcome = r.outcome;
  const correct = r.correct;
  const score = r.score;
  const text = r.feedback_text;
  const isStatus = (v: unknown): v is "assessed" | "unassessed" => v === "assessed" || v === "unassessed";
  const isOutcome = (v: unknown): v is AssessmentFeedback["outcome"] =>
    v === "correct" || v === "incorrect" || v === "partial" || v === "uncertain";
  if (!isStatus(status)) {
    throw new ApiError("parse", null, { message: "Invalid assessment feedback" });
  }
  if (correct !== undefined && correct !== null && typeof correct !== "boolean") {
    throw new ApiError("parse", null, { message: "Invalid assessment correctness" });
  }
  if (score !== undefined && score !== null &&
    (typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1)) {
    throw new ApiError("parse", null, { message: "Invalid assessment score" });
  }
  if (outcome === "uncertain") {
    if (status !== "unassessed" || (correct !== null && correct !== undefined) || (score !== null && score !== undefined)) {
      throw new ApiError("parse", null, { message: "Invalid uncertain assessment feedback" });
    }
  } else if (status === "assessed") {
    if (!isOutcome(outcome) || outcome === "uncertain" ||
      (correct !== null && correct !== undefined && typeof correct !== "boolean") ||
      typeof score !== "number" || !Number.isFinite(score)) {
      throw new ApiError("parse", null, { message: "Incomplete assessed feedback" });
    }
    if (
      (outcome === "correct" && correct !== true) ||
      (outcome === "incorrect" && correct === true) ||
      (outcome === "partial" && correct !== false)
    ) {
      throw new ApiError("parse", null, { message: "Inconsistent assessed feedback" });
    }
  } else if (status === "unassessed" || !isOutcome(outcome)) {
    throw new ApiError("parse", null, { message: "Invalid assessment feedback" });
  }
  if (typeof text !== "string" || !text.trim()) {
    throw new ApiError("parse", null, { message: "Invalid assessment feedback text" });
  }
  return {
    status,
    outcome: outcome as AssessmentFeedback["outcome"],
    correct: typeof correct === "boolean" ? correct : null,
    score: typeof score === "number" ? score : null,
    feedbackText: typeof text === "string" ? text : null,
  };
}

function objectOf(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

// A malformed context only hides "Xem ngữ cảnh"; the question itself still works.
function parseMcqContext(raw: unknown): McqContext | null {
  const r = objectOf(raw);
  if (!r) return null;
  if (r.kind === "video" && typeof r.library_item_id === "string" && UUID_RE.test(r.library_item_id)
      && typeof r.start_ms === "number" && Number.isInteger(r.start_ms) && r.start_ms >= 0) {
    return { kind: "video", library_item_id: r.library_item_id, start_ms: r.start_ms };
  }
  if (r.kind === "example" && typeof r.source_kind === "string") {
    return { kind: "example", source_kind: r.source_kind };
  }
  return null;
}
