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
  // The same sense in the support language; null when the server could not translate it.
  meaning: string | null;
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
          meaning: optionalText(s.meaning),
        };
      }),
      sourceName: optionalText(r.source_name),
      sourceLicense: optionalText(r.source_license),
      sourceUrl: optionalText(r.source_url),
      author: optionalText(r.author),
    };
  });
}

// ADR-020 section 4: examples for a saved word. A dictionary example carries its source and
// licence; an AI-written one is always labelled as such.
export interface ExampleSentence {
  id: string;
  text: string;
  startCodepoint: number | null;
  endCodepoint: number | null;
  translation: string | null;
  sourceKind: "dictionary" | "generated" | "occurrence" | "corpus";
  aiGenerated: boolean;
  sourceName: string | null;
  licenseName: string | null;
  licenseUrl: string | null;
  sourceUrl: string | null;
  author: string | null;
}

function optionalNumber(value: unknown): number | null {
  if (value === null || value === undefined) return null;
  if (typeof value !== "number") fail();
  return value;
}

export function parseExamples(raw: unknown): ExampleSentence[] {
  const examples = record(raw).examples;
  if (!Array.isArray(examples)) fail();
  return examples.map((item) => {
    const r = record(item);
    const kind = r.source_kind;
    if (kind !== "dictionary" && kind !== "generated" && kind !== "occurrence" && kind !== "corpus") fail();
    if (typeof r.ai_generated !== "boolean") fail();
    return {
      id: text(r.id),
      text: text(r.text),
      startCodepoint: optionalNumber(r.start_codepoint),
      endCodepoint: optionalNumber(r.end_codepoint),
      translation: optionalText(r.translation),
      sourceKind: kind,
      aiGenerated: r.ai_generated,
      sourceName: optionalText(r.source_name),
      licenseName: optionalText(r.license_name),
      licenseUrl: optionalText(r.license_url),
      sourceUrl: optionalText(r.source_url),
      author: optionalText(r.author),
    };
  });
}
