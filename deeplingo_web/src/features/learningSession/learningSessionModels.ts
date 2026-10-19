import { ApiError } from "../../lib/api/errors";
import type { VideoLearningSessionNext, VideoLearningSessionStart } from "../../lib/api/dto";
import { parseActivityResult } from "../shared/activities/activityModels";

const START_STATUSES = ["planned", "active", "completed"] as const;
const NEXT_STATUSES = ["active", "completed", "materialization_failed"] as const;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface QuickReviewPreview {
  language_code: string;
  due_count: number;
  new_count: number;
}

export function parseQuickReviewPreview(raw: unknown): QuickReviewPreview {
  const r = object(raw, "Invalid quick review response");
  const count = (value: unknown) => {
    if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
      throw new ApiError("parse", null, { message: "Invalid quick review response" });
    }
    return value;
  };
  if (typeof r.language_code !== "string" || !r.language_code) {
    throw new ApiError("parse", null, { message: "Invalid quick review response" });
  }
  return { language_code: r.language_code, due_count: count(r.due_count), new_count: count(r.new_count) };
}

export function parseVideoSessionStart(raw: unknown): VideoLearningSessionStart {
  const r = object(raw, "Invalid learning session start response");
  const sessionId = typeof r.session_id === "string" ? r.session_id : "";
  const status = typeof r.status === "string" ? r.status : "";
  const created = r.created;
  const count = r.activity_count;
  const nextId = r.next_session_activity_id;
  if (
    !UUID_RE.test(sessionId) ||
    r.session_type !== "practice" ||
    typeof created !== "boolean" ||
    typeof count !== "number" || !Number.isSafeInteger(count) || count < 1 || count > 3 ||
    (nextId !== null && (typeof nextId !== "string" || !UUID_RE.test(nextId)))
  ) {
    throw new ApiError("parse", null, { message: "Invalid learning session start response" });
  }
  if (!(START_STATUSES as readonly string[]).includes(status)) {
    throw new ApiError("parse", null, { message: "Invalid learning session start response" });
  }
  if ((status === "completed") !== (nextId === null)) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session start state" });
  }
  return {
    session_id: sessionId,
    session_type: "practice",
    status,
    created,
    activity_count: count,
    next_session_activity_id: nextId as string | null,
  };
}

export function parseVideoSessionNext(raw: unknown): VideoLearningSessionNext {
  const r = object(raw, "Invalid learning session progression response");
  const sessionId = typeof r.session_id === "string" ? r.session_id : "";
  const status = typeof r.status === "string" ? r.status : "";
  const activityCount = r.activity_count;
  const completedCount = r.completed_count;
  const currentActivity = r.current_activity;
  const known = r.known;
  if (known !== undefined && known !== null && typeof known !== "boolean") {
    throw new ApiError("parse", null, { message: "Invalid learning session progression response" });
  }
  if (
    !UUID_RE.test(sessionId) ||
    typeof activityCount !== "number" || !Number.isSafeInteger(activityCount) || activityCount < 1 || activityCount > 3 ||
    typeof completedCount !== "number" || !Number.isSafeInteger(completedCount) ||
    completedCount < 0 || completedCount > activityCount ||
    (currentActivity !== null && currentActivity !== undefined &&
      (!currentActivity || typeof currentActivity !== "object" || Array.isArray(currentActivity)))
  ) {
    throw new ApiError("parse", null, { message: "Invalid learning session progression response" });
  }
  if (!(NEXT_STATUSES as readonly string[]).includes(status)) {
    throw new ApiError("parse", null, { message: "Invalid learning session progression response" });
  }
  if ((status === "active") !== (currentActivity != null)) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session activity state" });
  }
  if (status === "completed" && completedCount !== activityCount) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session completion" });
  }
  if (status !== "completed" && completedCount >= activityCount) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session counts" });
  }
  if (currentActivity !== null && currentActivity !== undefined && !parseActivityResult(currentActivity)) {
    throw new ApiError("parse", null, { message: "Invalid learning session activity" });
  }
  return {
    session_id: sessionId,
    status,
    activity_count: activityCount,
    completed_count: completedCount,
    current_activity: (currentActivity ?? null) as VideoLearningSessionNext["current_activity"],
    known: typeof known === "boolean" ? known : null,
  };
}

function object(value: unknown, message: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError("parse", null, { message });
  }
  return value as Record<string, unknown>;
}
