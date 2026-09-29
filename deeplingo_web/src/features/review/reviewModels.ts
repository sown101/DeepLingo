import { ApiError } from "../../lib/api/errors";
import type { ReviewQueuePreview, ReviewSessionState } from "../../lib/api/dto";
import { parseActivityResult } from "../shared/activities/activityModels";

const STATUSES = ["nothing_due", "active", "completed", "materialization_failed"] as const;
type Status = (typeof STATUSES)[number];
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function parseReviewQueuePreview(raw: unknown): ReviewQueuePreview {
  const r = object(raw, "Invalid review queue response");
  const available = nonNegative(r.available_count);
  const due = nonNegative(r.due_count);
  const overdue = nonNegative(r.overdue_count);
  const fresh = nonNegative(r.new_count);
  if (available !== due + overdue + fresh) {
    throw new ApiError("parse", null, { message: "Inconsistent review queue counts" });
  }
  return { available_count: available, due_count: due, overdue_count: overdue, new_count: fresh };
}

export function parseReviewSessionState(raw: unknown): ReviewSessionState {
  const r = object(raw, "Invalid review session response");
  const status = r.status;
  if (typeof status !== "string" || !STATUSES.includes(status as Status)) {
    throw new ApiError("parse", null, { message: "Invalid review session status" });
  }
  const progressRaw = r.progress;
  if (!progressRaw || typeof progressRaw !== "object" || Array.isArray(progressRaw)) {
    throw new ApiError("parse", null, { message: "Invalid review progress" });
  }
  const p = progressRaw as Record<string, unknown>;
  const current = p.current_position;
  if (current !== null && (typeof current !== "number" || !Number.isSafeInteger(current) || current < 1 || current > nonNegative(p.total))) {
    throw new ApiError("parse", null, { message: "Invalid review progress position" });
  }
  const progress = {
    total: nonNegative(p.total),
    completed: nonNegative(p.completed),
    pending: nonNegative(p.pending),
    ready: nonNegative(p.ready),
    failed: nonNegative(p.failed),
    remaining: nonNegative(p.remaining),
    current_position: current as number | null,
  };
  if (
    progress.total !== progress.completed + progress.pending + progress.ready + progress.failed ||
    progress.remaining !== progress.pending + progress.ready ||
    (progress.remaining === 0) !== (current === null)
  ) {
    throw new ApiError("parse", null, { message: "Inconsistent review progress counts" });
  }
  let sessionId: string | null = null;
  if (r.session !== null) {
    if (!r.session || typeof r.session !== "object" || Array.isArray(r.session)) {
      throw new ApiError("parse", null, { message: "Invalid review session" });
    }
    const s = r.session as Record<string, unknown>;
    if (typeof s.id !== "string" || !UUID_RE.test(s.id)) {
      throw new ApiError("parse", null, { message: "Invalid review session" });
    }
    sessionId = s.id;
  }
  if (status === "active" && sessionId === null) {
    throw new ApiError("parse", null, { message: "Active review session has no identity" });
  }
  if (status !== "nothing_due" && sessionId === null) {
    throw new ApiError("parse", null, { message: "Review session state has no identity" });
  }
  if (
    (status === "nothing_due" && (progress.total !== 0 || sessionId !== null)) ||
    (status === "completed" && (progress.total < 1 || progress.remaining !== 0)) ||
    (status === "active" && progress.total > 0 && progress.remaining === 0) ||
    (status === "materialization_failed" && progress.remaining === 0)
  ) {
    throw new ApiError("parse", null, { message: "Inconsistent review session status" });
  }
  const currentActivity = r.current_activity;
  if (!Object.prototype.hasOwnProperty.call(r, "current_activity") ||
    (currentActivity !== null && (!currentActivity || typeof currentActivity !== "object" || Array.isArray(currentActivity)))) {
    throw new ApiError("parse", null, { message: "Invalid current activity" });
  }
  if (currentActivity !== null && !parseActivityResult(currentActivity)) {
    throw new ApiError("parse", null, { message: "Invalid current activity" });
  }
  if (status !== "active" && currentActivity !== null) {
    throw new ApiError("parse", null, { message: "Inconsistent review activity state" });
  }
  return {
    status: status as ReviewSessionState["status"],
    session: sessionId ? { id: sessionId } : null,
    progress,
    current_activity: (currentActivity ?? null) as ReviewSessionState["current_activity"],
  };
}

function object(value: unknown, message: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError("parse", null, { message });
  }
  return value as Record<string, unknown>;
}

function nonNegative(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new ApiError("parse", null, { message: "Invalid non-negative integer" });
  }
  return value;
}
