import { ApiError } from "../../lib/api/errors";
import type { ReviewQueuePreview, ReviewSessionState } from "../../lib/api/dto";

const STATUSES = ["nothing_due", "active", "completed", "materialization_failed"] as const;
type Status = (typeof STATUSES)[number];

export function parseReviewQueuePreview(raw: unknown): ReviewQueuePreview {
  const r = object(raw, "Invalid review queue response");
  return {
    available_count: nonNegative(r.available_count),
    due_count: nonNegative(r.due_count),
    overdue_count: nonNegative(r.overdue_count),
    new_count: nonNegative(r.new_count),
  };
}

export function parseReviewSessionState(raw: unknown): ReviewSessionState {
  const r = object(raw, "Invalid review session response");
  const status = r.status;
  if (typeof status !== "string" || !STATUSES.includes(status as Status)) {
    throw new ApiError("parse", null, { message: "Invalid review session status" });
  }
  const progressRaw = r.progress;
  if (!progressRaw || typeof progressRaw !== "object") {
    throw new ApiError("parse", null, { message: "Invalid review progress" });
  }
  const p = progressRaw as Record<string, unknown>;
  const current = p.current_position;
  if (current !== null && current !== undefined && (typeof current !== "number" || current < 1)) {
    throw new ApiError("parse", null, { message: "Invalid review progress position" });
  }
  let sessionId: string | null = null;
  if (r.session !== null && r.session !== undefined) {
    if (typeof r.session !== "object") {
      throw new ApiError("parse", null, { message: "Invalid review session" });
    }
    const s = r.session as Record<string, unknown>;
    if (typeof s.id !== "string") {
      throw new ApiError("parse", null, { message: "Invalid review session" });
    }
    sessionId = s.id;
  }
  if (status === "active" && sessionId === null) {
    throw new ApiError("parse", null, { message: "Active review session has no identity" });
  }
  const currentActivity = r.current_activity;
  if (currentActivity !== null && currentActivity !== undefined && typeof currentActivity !== "object") {
    throw new ApiError("parse", null, { message: "Invalid current activity" });
  }
  return {
    status: status as ReviewSessionState["status"],
    session: sessionId ? { id: sessionId } : null,
    progress: {
      total: nonNegative(p.total),
      completed: nonNegative(p.completed),
      pending: nonNegative(p.pending),
      ready: nonNegative(p.ready),
      failed: nonNegative(p.failed),
      remaining: nonNegative(p.remaining),
      current_position: typeof current === "number" ? current : null,
    },
    current_activity: (currentActivity ?? null) as ReviewSessionState["current_activity"],
    created: typeof r.created === "boolean" ? r.created : undefined,
    messages: Array.isArray(r.messages) ? r.messages.filter((m): m is string => typeof m === "string") : undefined,
  };
}

function object(value: unknown, message: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError("parse", null, { message });
  }
  return value as Record<string, unknown>;
}

function nonNegative(value: unknown): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
    throw new ApiError("parse", null, { message: "Invalid non-negative integer" });
  }
  return value;
}
