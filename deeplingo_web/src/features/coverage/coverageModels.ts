import { ApiError } from "../../lib/api/errors";

// L1c: how much of a video the learner is likely to follow. Always an estimate made by the server
// from the transcript and the dictionary; the client only shows it.
export type CoverageLabel = "suitable" | "challenging" | "hard";

export interface LevelShare {
  level: string; // a level label, "unlisted" or "unmatched"
  tokens: number;
  share: number;
}

export interface UnknownWord {
  text: string;
  occurrences: number;
  level: string | null;
  levelDerived: boolean; // the level was inferred from the word's characters, not named by the dictionary
}

export interface VideoCoverage {
  libraryItemId: string;
  languageCode: string;
  coverage: number;
  label: CoverageLabel;
  tokenCount: number;
  knownTokens: number;
  declaredLevel: string | null;
  speechRateWpm: number | null;
  distribution: LevelShare[];
  topUnknown: UnknownWord[];
  wordsToTarget: number | null;
  targetCoverage: number;
  unmatchedShare: number;
  derivedShare: number; // share of words whose level was inferred
}

// One video in the learner's recommendation list; everything but the id is null while no word
// profile exists yet for the video.
export interface CoverageSummary {
  libraryItemId: string;
  languageCode: string | null;
  coverage: number | null;
  label: CoverageLabel | null;
  speechRateWpm: number | null;
  wordsToTarget: number | null;
}

export const LABEL_TEXT: Record<CoverageLabel, string> = {
  suitable: "Comfortable",
  challenging: "Challenging",
  hard: "Hard",
};

function fail(): never {
  throw new ApiError("parse", null, { message: "Invalid coverage response" });
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail();
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== "string") fail();
  return value;
}

function optionalText(value: unknown): string | null {
  return value === null || value === undefined ? null : text(value);
}

function num(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) fail();
  return value;
}

function optionalNum(value: unknown): number | null {
  return value === null || value === undefined ? null : num(value);
}

function label(value: unknown): CoverageLabel {
  if (value !== "suitable" && value !== "challenging" && value !== "hard") fail();
  return value;
}

export function parseVideoCoverage(raw: unknown): VideoCoverage {
  const r = record(raw);
  if (!Array.isArray(r.distribution) || !Array.isArray(r.top_unknown)) fail();
  return {
    libraryItemId: text(r.library_item_id),
    languageCode: text(r.language_code),
    coverage: num(r.coverage),
    label: label(r.label),
    tokenCount: num(r.token_count),
    knownTokens: num(r.known_tokens),
    declaredLevel: optionalText(r.declared_level),
    speechRateWpm: optionalNum(r.speech_rate_wpm),
    distribution: r.distribution.map((item) => {
      const s = record(item);
      return { level: text(s.level), tokens: num(s.tokens), share: num(s.share) };
    }),
    topUnknown: r.top_unknown.map((item) => {
      const w = record(item);
      return { text: text(w.text), occurrences: num(w.occurrences), level: optionalText(w.level), levelDerived: w.level_derived === true };
    }),
    wordsToTarget: optionalNum(r.words_to_target),
    targetCoverage: num(r.target_coverage),
    unmatchedShare: num(r.unmatched_share),
    derivedShare: r.derived_share === undefined ? 0 : num(r.derived_share),
  };
}

export function parseCoverageSummaries(raw: unknown): CoverageSummary[] {
  if (!Array.isArray(raw)) fail();
  return raw.map((item) => {
    const r = record(item);
    return {
      libraryItemId: text(r.library_item_id),
      languageCode: optionalText(r.language_code),
      coverage: optionalNum(r.coverage),
      label: r.label === null || r.label === undefined ? null : label(r.label),
      speechRateWpm: optionalNum(r.speech_rate_wpm),
      wordsToTarget: optionalNum(r.words_to_target),
    };
  });
}

// How many different words of the learner's profiled videos they probably know, per language (an estimate).
export interface VocabularyEstimate { languageCode: string; knownWords: number; libraryWords: number; videos: number }

export function parseVocabularyEstimates(raw: unknown): VocabularyEstimate[] {
  if (!Array.isArray(raw)) fail();
  return raw.map(item => {
    const r = record(item);
    const known = num(r.known_words), library = num(r.library_words);
    if (known > library || !Number.isInteger(known) || !Number.isInteger(library)) fail();
    return { languageCode: text(r.language_code), knownWords: known, libraryWords: library, videos: num(r.videos) };
  });
}

// "About 1,200": exact below a hundred, otherwise to the nearest ten, so the figure never claims precision.
export function roughly(value: number): number {
  return value < 100 ? value : Math.round(value / 10) * 10;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

// Level keys the server may send besides real level labels.
export function levelName(level: string): string {
  if (level === "unlisted") return "No level";
  if (level === "unmatched") return "Not in dictionary";
  return level;
}
