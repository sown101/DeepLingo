import type { ReviewMode } from "./reviewModels";

/** The server takes at most this many chosen words for one pass. */
export const MAX_SESSION_WORDS = 50;

/** Where a notebook scope lives: a notebook id, "all", or "level-0" .. "level-4" of the shelf chart. */
export function scopeHref(scope: string): string {
  if (scope === "all") return "/words";
  const level = /^level-([0-4])$/.exec(scope);
  if (level) return `/words?level=${level[1]}`;
  return `/words/lists/${encodeURIComponent(scope)}`;
}

/** The one review session: a deck (language), how to practise, and optionally exactly these words. */
export function sessionHref(language: string, mode: ReviewMode, conceptIds: string[] = [], back?: string): string {
  const params = new URLSearchParams({ mode });
  if (conceptIds.length) params.set("concepts", conceptIds.slice(0, MAX_SESSION_WORDS).join(","));
  if (back) params.set("back", back);
  return `/review/${encodeURIComponent(language)}?${params}`;
}
