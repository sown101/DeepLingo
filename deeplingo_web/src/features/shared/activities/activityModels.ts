import { ApiError } from "../../../lib/api/errors";
import type {
  ActivityExecutionResult,
  ActivityType,
  AudioExecutionPayload,
  ClozeExecution,
  DictationExecution,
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

export function parseActivityResult(raw: ActivityExecutionResult | null | undefined): ParsedActivity | null {
  if (!raw || typeof raw !== "object" || raw.status !== "ready" || !raw.activity) {
    return null;
  }
  const a = raw.activity;
  const id = typeof a.session_activity_id === "string" ? a.session_activity_id : "";
  const language = typeof a.language_code === "string" ? a.language_code : "";
  const type = a.activity_type;
  if (!id || !language) return null;
  const learningObjectId =
    typeof a.learning_object_id === "string" && a.learning_object_id ? a.learning_object_id : null;
  const execution = a.execution;
  const base = { sessionActivityId: id, activityType: type, languageCode: language, learningObjectId };
  switch (type) {
    case "mcq": {
      const e = objectOf(execution);
      if (
        e &&
        typeof e.question === "string" &&
        Array.isArray(e.options) &&
        e.options.length === 4 &&
        e.options.every((o) => typeof o === "string")
      ) {
        return { ...base, activityType: "mcq", payload: { kind: "mcq", execution: { question: e.question, options: e.options as string[] } } };
      }
      break;
    }
    case "cloze": {
      const e = objectOf(execution);
      if (e && typeof e.cloze_text === "string" && e.cloze_text.length > 0) {
        return { ...base, activityType: "cloze", payload: { kind: "cloze", execution: { cloze_text: e.cloze_text } } };
      }
      break;
    }
    case "dictation": {
      const e = objectOf(execution);
      const audio = e ? parseAudioPayload(e.audio) : null;
      if (e && audio) {
        return {
          ...base,
          activityType: "dictation",
          payload: {
            kind: "dictation",
            execution: {
              audio,
              start_ms: typeof e.start_ms === "number" ? e.start_ms : audio.start_ms,
              end_ms: typeof e.end_ms === "number" ? e.end_ms : audio.end_ms,
              prompt: typeof e.prompt === "string" ? e.prompt : "Type what you hear.",
            },
          },
        };
      }
      break;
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
      break;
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
      break;
    }
    default:
      break;
  }
  return { ...base, activityType: "unknown", payload: { kind: "unknown" } };
}

export function parseAudioPayload(raw: unknown): AudioExecutionPayload | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (
    r.kind !== "source_media_window" ||
    typeof r.provider !== "string" ||
    typeof r.external_video_id !== "string" ||
    typeof r.start_ms !== "number" || !Number.isInteger(r.start_ms) || r.start_ms < 0 ||
    typeof r.end_ms !== "number" || !Number.isInteger(r.end_ms) || r.end_ms <= r.start_ms
  ) {
    return null;
  }
  return {
    kind: "source_media_window",
    provider: r.provider,
    external_video_id: r.external_video_id,
    start_ms: r.start_ms,
    end_ms: r.end_ms,
    watch_url: typeof r.watch_url === "string" ? r.watch_url : null,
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
  if (typeof attempt.attempt_id !== "string" || !attempt.attempt_id) {
    throw new ApiError("parse", null, { message: "Invalid attempt receipt" });
  }
  return { attemptId: attempt.attempt_id };
}

export function parseAssessmentFeedback(raw: unknown): AssessmentFeedback {
  if (!raw || typeof raw !== "object") {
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
  if (correct !== null && typeof correct !== "boolean") {
    throw new ApiError("parse", null, { message: "Invalid assessment correctness" });
  }
  if (score !== null && (typeof score !== "number" || score < 0 || score > 1)) {
    throw new ApiError("parse", null, { message: "Invalid assessment score" });
  }
  if (outcome === "uncertain") {
    if (status !== "unassessed" || correct !== null || score !== null) {
      throw new ApiError("parse", null, { message: "Invalid uncertain assessment feedback" });
    }
  } else if (status === "assessed") {
    if (!isOutcome(outcome) || typeof correct !== "boolean" || typeof score !== "number") {
      throw new ApiError("parse", null, { message: "Incomplete assessed feedback" });
    }
  } else if (!isOutcome(outcome)) {
    throw new ApiError("parse", null, { message: "Invalid assessment feedback" });
  }
  return {
    status,
    outcome: (isOutcome(outcome) ? outcome : "uncertain"),
    correct: typeof correct === "boolean" ? correct : null,
    score: typeof score === "number" ? score : null,
    feedbackText: typeof text === "string" ? text : null,
  };
}

function objectOf(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}
