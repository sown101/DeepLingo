import { ApiError } from "../../lib/api/errors";

// ADR-020 My words. The server resolves every Concept and alone decides "known";
// the client only shows these views and sends selectors.
export type WordList = "saved" | "known";

export interface MyWord {
  conceptId: string;
  languageCode: string;
  text: string;
  kind: string;
  gloss: string | null;
  list: WordList;
  saved: boolean;
  saveSource: "lookup" | "manual" | "occurrence" | null;
  addedAt: string | null;
  masteryState: string | null;
  masteryOverall: number | null;
  nextReviewAt: string | null;
}

export interface DictionarySense {
  senseId: string;
  text: string;
  partOfSpeech: string | null;
  reading: string | null;
  example: string | null;
}

export interface DictionaryEntryResult {
  entryId: string;
  headword: string;
  level: string | null;
  senses: DictionarySense[];
  sourceName: string | null;
  sourceLicense: string | null;
  sourceUrl: string | null;
}

function fail(): never {
  throw new ApiError("parse", null, { message: "Invalid words response" });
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
  if (value === null || value === undefined) return null;
  return text(value);
}

export function parseMyWord(raw: unknown): MyWord {
  const r = record(raw);
  const list = r.list;
  if (list !== "saved" && list !== "known") fail();
  const source = r.save_source;
  if (source !== null && source !== undefined && source !== "lookup" && source !== "manual" && source !== "occurrence") fail();
  const overall = r.mastery_overall;
  if (overall !== null && overall !== undefined && typeof overall !== "number") fail();
  if (typeof r.saved !== "boolean") fail();
  return {
    conceptId: text(r.concept_id),
    languageCode: text(r.language_code),
    text: text(r.text),
    kind: text(r.kind),
    gloss: optionalText(r.gloss),
    list,
    saved: r.saved,
    saveSource: (source ?? null) as MyWord["saveSource"],
    addedAt: optionalText(r.added_at),
    masteryState: optionalText(r.mastery_state),
    masteryOverall: typeof overall === "number" ? overall : null,
    nextReviewAt: optionalText(r.next_review_at),
  };
}

export function parseMyWords(raw: unknown): MyWord[] {
  const words = record(raw).words;
  if (!Array.isArray(words)) fail();
  return words.map(parseMyWord);
}

export function parseDictionarySearch(raw: unknown): DictionaryEntryResult[] {
  if (!Array.isArray(raw)) fail();
  return raw.map((item) => {
    const r = record(item);
    if (!Array.isArray(r.senses)) fail();
    return {
      entryId: text(r.entry_id),
      headword: text(r.headword),
      level: optionalText(r.level),
      senses: r.senses.map((sense) => {
        const s = record(sense);
        return {
          senseId: text(s.sense_id),
          text: text(s.text),
          partOfSpeech: optionalText(s.part_of_speech),
          reading: optionalText(s.reading),
          example: optionalText(s.example),
        };
      }),
      sourceName: optionalText(r.source_name),
      sourceLicense: optionalText(r.source_license),
      sourceUrl: optionalText(r.source_url),
    };
  });
}
