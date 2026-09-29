import { ApiError } from "../../lib/api/errors";
import type { VideoLearningSessionNext, VideoLearningSessionStart } from "../../lib/api/dto";

const SESSION_STATUSES = ["planned", "active", "completed", "materialization_failed"] as const;
export type SessionStatus = (typeof SESSION_STATUSES)[number];

export function parseVideoSessionStart(raw: unknown): VideoLearningSessionStart {
  const r = object(raw, "Invalid learning session start response");
  const sessionId = typeof r.session_id === "string" ? r.session_id : "";
  const status = typeof r.status === "string" ? r.status : "";
  const created = r.created;
  const count = r.activity_count;
  const nextId = r.next_session_activity_id;
  if (
    !sessionId ||
    r.session_type !== "practice" ||
    typeof created !== "boolean" ||
    typeof count !== "number" || !Number.isInteger(count) || count < 1 ||
    (nextId !== null && nextId !== undefined && typeof nextId !== "string")
  ) {
    throw new ApiError("parse", null, { message: "Invalid learning session start response" });
  }
  if (!SESSION_STATUSES.includes(status as SessionStatus)) {
    throw new ApiError("parse", null, { message: "Invalid learning session start response" });
  }
  return {
    session_id: sessionId,
    session_type: "practice",
    status,
    created,
    activity_count: count,
    next_session_activity_id: typeof nextId === "string" ? nextId : null,
  };
}

export function parseVideoSessionNext(raw: unknown): VideoLearningSessionNext {
  const r = object(raw, "Invalid learning session progression response");
  const sessionId = typeof r.session_id === "string" ? r.session_id : "";
  const status = typeof r.status === "string" ? r.status : "";
  const activityCount = r.activity_count;
  const completedCount = r.completed_count;
  const currentActivity = r.current_activity;
  if (
    !sessionId ||
    typeof activityCount !== "number" || !Number.isInteger(activityCount) || activityCount < 1 ||
    typeof completedCount !== "number" || !Number.isInteger(completedCount) ||
    completedCount < 0 || completedCount > activityCount ||
    (currentActivity !== null && currentActivity !== undefined && typeof currentActivity !== "object")
  ) {
    throw new ApiError("parse", null, { message: "Invalid learning session progression response" });
  }
  if (!SESSION_STATUSES.includes(status as SessionStatus)) {
    throw new ApiError("parse", null, { message: "Invalid learning session progression response" });
  }
  if ((status === "active") !== (currentActivity != null)) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session activity state" });
  }
  if (status === "completed" && completedCount !== activityCount) {
    throw new ApiError("parse", null, { message: "Inconsistent learning session completion" });
  }
  return {
    session_id: sessionId,
    status,
    activity_count: activityCount,
    completed_count: completedCount,
    current_activity: (currentActivity ?? null) as VideoLearningSessionNext["current_activity"],
  };
}

function object(value: unknown, message: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError("parse", null, { message });
  }
  return value as Record<string, unknown>;
}
