import { ApiError } from "../../lib/api/errors";
import { parseRegion, type StudyRegionView } from "../video/workspace/workspaceModels";

// M2.2 "Continue learning": the server picks the learner's latest Library video with a saved watch
// position or study part. The client only shows it and links to Watch, which resumes from there.
export interface ContinueLearningItem {
  library_item_id: string;
  title: string;
  thumbnail_url: string | null;
  duration_ms: number | null;
  position_ms: number | null;
  region: StudyRegionView | null;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function fail(): never {
  throw new ApiError("parse", null, { message: "Invalid continue-learning response" });
}

function optionalInt(value: unknown, min: number): number | null {
  if (value === null || value === undefined) return null;
  return typeof value === "number" && Number.isSafeInteger(value) && value >= min ? value : fail();
}

export function parseContinueLearning(raw: unknown): ContinueLearningItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) fail();
  const item = (raw as Record<string, unknown>).item;
  if (item === null || item === undefined) return null;
  if (typeof item !== "object" || Array.isArray(item)) fail();
  const r = item as Record<string, unknown>;
  if (typeof r.library_item_id !== "string" || !UUID_RE.test(r.library_item_id)) fail();
  if (typeof r.title !== "string") fail();
  const thumbnail = r.thumbnail_url ?? null;
  if (thumbnail !== null && typeof thumbnail !== "string") fail();
  const view = {
    library_item_id: r.library_item_id,
    title: r.title,
    thumbnail_url: thumbnail as string | null,
    duration_ms: optionalInt(r.duration_ms, 0),
    position_ms: optionalInt(r.position_ms, 0),
    region: parseRegion(r.region),
  };
  // Nothing to resume is "no item", never an empty card.
  return view.position_ms === null && view.region === null ? fail() : view;
}
