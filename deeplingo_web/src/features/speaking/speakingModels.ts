import { ApiError } from "../../lib/api/errors";

// Learner-facing speaking-practice projections (ADR-014). Scores are server
// practice estimates for display only; nothing here is learner state.

export type FeedbackBand = "excellent" | "good" | "fair" | "retry";
export type WordErrorType =
  | "none" | "mispronunciation" | "omission" | "insertion"
  | "unexpected_break" | "missing_break" | "monotone" | "other";

export interface SpeakingScores {
  pronunciation: number;
  accuracy: number;
  fluency: number;
  completeness: number;
  prosody: number | null;
}

export interface SpeakingWord {
  word: string;
  accuracy: number;
  error_type: WordErrorType;
  phonemes: { phoneme: string; accuracy: number }[];
}

export interface ShadowingAssessment {
  segment_id: string;
  reference_text: string;
  recognized_text: string;
  band: FeedbackBand;
  scores: SpeakingScores;
  words: SpeakingWord[];
  attempt_duration_ms: number;
  reference_duration_ms: number;
  spoken_duration_ms: number | null;
}

export interface JamTopic {
  id: string;
  category: string;
  title: string;
}

export interface JamHint {
  id: string;
  text: string;
  kind: string;
  meaning: string | null;
  tip: string | null;
  example: string | null;
  source: "practiced" | "from_video";
}

export interface JamSession {
  ticket: string;
  expires_at: string;
  language_code: string;
  support_language_code: string;
  topic: { id: string; title: string; prompt: string; idea_starters: string[] };
  hints: JamHint[];
  extra_phrases: { text: string; meaning: string }[];
  duration_seconds: number;
  chunk_seconds: number;
  hint_source: "coach" | "basic";
}

export interface JamLiveResult {
  sequence: number;
  text: string;
  used_hint_ids: string[];
  suggested_hint_ids: string[];
}

export interface JamReport {
  topic: { id: string; title: string; prompt: string };
  transcript: string;
  metrics: {
    duration_ms: number;
    speech_ms: number;
    word_count: number;
    words_per_minute: number | null;
    filler_count: number;
    long_pause_count: number;
    longest_pause_ms: number;
  };
  used_hint_ids: string[];
  hint_count: number;
  feedback_status: "ready" | "unavailable";
  summary: string | null;
  strengths: string[];
  corrections: { quote: string; better: string; explanation: string; kind: "grammar" | "vocabulary" | "naturalness" }[];
  missed_opportunities: { hint_id: string; text: string; example: string }[];
  on_topic: boolean | null;
  pronunciation: { band: FeedbackBand; scores: SpeakingScores; weak_words: string[] } | null;
}

const BANDS = ["excellent", "good", "fair", "retry"] as const;
const ERROR_TYPES = [
  "none", "mispronunciation", "omission", "insertion", "unexpected_break", "missing_break", "monotone", "other",
] as const;
const CORRECTION_KINDS = ["grammar", "vocabulary", "naturalness"] as const;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function fail(message: string): never {
  throw new ApiError("parse", null, { message });
}

function obj(value: unknown, what: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail(`Invalid ${what}`);
  return value as Record<string, unknown>;
}

function text(value: unknown, what: string, allowEmpty = false): string {
  if (typeof value !== "string" || (!allowEmpty && value.trim().length === 0)) fail(`Invalid ${what}`);
  return value;
}

function nullableText(value: unknown, what: string): string | null {
  return value === null || value === undefined ? null : text(value, what);
}

function int(value: unknown, what: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) fail(`Invalid ${what}`);
  return value;
}

function nullableInt(value: unknown, what: string): number | null {
  return value === null || value === undefined ? null : int(value, what);
}

function score(value: unknown, what: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 100) fail(`Invalid ${what}`);
  return value;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[], what: string): T {
  if (typeof value !== "string" || !(allowed as readonly string[]).includes(value)) fail(`Invalid ${what}`);
  return value as T;
}

function list<T>(value: unknown, what: string, item: (entry: unknown) => T): T[] {
  if (!Array.isArray(value)) fail(`Invalid ${what}`);
  return value.map(item);
}

function ids(value: unknown, what: string): string[] {
  return list(value, what, (entry) => text(entry, what));
}

export function parseScores(raw: unknown): SpeakingScores {
  const r = obj(raw, "scores");
  return {
    pronunciation: score(r.pronunciation, "pronunciation"),
    accuracy: score(r.accuracy, "accuracy"),
    fluency: score(r.fluency, "fluency"),
    completeness: score(r.completeness, "completeness"),
    prosody: r.prosody === null || r.prosody === undefined ? null : score(r.prosody, "prosody"),
  };
}

export function parseShadowingAssessment(raw: unknown, expectedSegmentId: string): ShadowingAssessment {
  const r = obj(raw, "shadowing assessment");
  const segmentId = text(r.segment_id, "segment_id");
  if (!UUID_RE.test(segmentId) || segmentId !== expectedSegmentId) fail("Mismatched shadowing segment");
  return {
    segment_id: segmentId,
    reference_text: text(r.reference_text, "reference_text"),
    recognized_text: text(r.recognized_text, "recognized_text", true),
    band: oneOf(r.band, BANDS, "band"),
    scores: parseScores(r.scores),
    words: list(r.words, "words", (entry) => {
      const w = obj(entry, "word");
      return {
        word: text(w.word, "word"),
        accuracy: score(w.accuracy, "word accuracy"),
        error_type: oneOf(w.error_type, ERROR_TYPES, "error_type"),
        phonemes: list(w.phonemes, "phonemes", (item) => {
          const p = obj(item, "phoneme");
          return { phoneme: text(p.phoneme, "phoneme"), accuracy: score(p.accuracy, "phoneme accuracy") };
        }),
      };
    }),
    attempt_duration_ms: int(r.attempt_duration_ms, "attempt_duration_ms"),
    reference_duration_ms: int(r.reference_duration_ms, "reference_duration_ms"),
    spoken_duration_ms: nullableInt(r.spoken_duration_ms, "spoken_duration_ms"),
  };
}

export function parseJamTopics(raw: unknown): JamTopic[] {
  const r = obj(raw, "topics");
  return list(r.topics, "topics", (entry) => {
    const t = obj(entry, "topic");
    return { id: text(t.id, "topic id"), category: text(t.category, "category"), title: text(t.title, "title") };
  });
}

export function parseJamSession(raw: unknown): JamSession {
  const r = obj(raw, "JAM session");
  const topic = obj(r.topic, "topic");
  const duration = int(r.duration_seconds, "duration_seconds");
  const chunk = int(r.chunk_seconds, "chunk_seconds");
  if (duration < 10 || duration > 180 || chunk < 2 || chunk > 12) fail("Invalid JAM timing");
  return {
    ticket: text(r.ticket, "ticket"),
    expires_at: text(r.expires_at, "expires_at"),
    language_code: text(r.language_code, "language_code"),
    support_language_code: text(r.support_language_code, "support_language_code"),
    topic: {
      id: text(topic.id, "topic id"),
      title: text(topic.title, "topic title"),
      prompt: text(topic.prompt, "topic prompt"),
      idea_starters: list(topic.idea_starters, "idea_starters", (entry) => text(entry, "idea starter")),
    },
    hints: list(r.hints, "hints", (entry) => {
      const h = obj(entry, "hint");
      return {
        id: text(h.id, "hint id"),
        text: text(h.text, "hint text"),
        kind: text(h.kind, "hint kind"),
        meaning: nullableText(h.meaning, "hint meaning"),
        tip: nullableText(h.tip, "hint tip"),
        example: nullableText(h.example, "hint example"),
        source: oneOf(h.source, ["practiced", "from_video"] as const, "hint source"),
      };
    }),
    extra_phrases: list(r.extra_phrases, "extra_phrases", (entry) => {
      const p = obj(entry, "phrase");
      return { text: text(p.text, "phrase"), meaning: text(p.meaning, "phrase meaning") };
    }),
    duration_seconds: duration,
    chunk_seconds: chunk,
    hint_source: oneOf(r.hint_source, ["coach", "basic"] as const, "hint_source"),
  };
}

export function parseJamLive(raw: unknown, expectedSequence: number, hintIds: Set<string>): JamLiveResult {
  const r = obj(raw, "JAM live result");
  const sequence = int(r.sequence, "sequence");
  if (sequence !== expectedSequence) fail("Mismatched JAM chunk");
  const used = ids(r.used_hint_ids, "used_hint_ids");
  const suggested = ids(r.suggested_hint_ids, "suggested_hint_ids");
  if ([...used, ...suggested].some((id) => !hintIds.has(id))) fail("Unknown JAM hint");
  return { sequence, text: text(r.text, "live text", true), used_hint_ids: used, suggested_hint_ids: suggested };
}

export function parseJamReport(raw: unknown): JamReport {
  const r = obj(raw, "JAM report");
  const topic = obj(r.topic, "topic");
  const metrics = obj(r.metrics, "metrics");
  const pronunciation = r.pronunciation === null || r.pronunciation === undefined
    ? null
    : (() => {
      const p = obj(r.pronunciation, "pronunciation");
      return {
        band: oneOf(p.band, BANDS, "band"),
        scores: parseScores(p.scores),
        weak_words: list(p.weak_words, "weak_words", (entry) => text(entry, "weak word")),
      };
    })();
  return {
    topic: { id: text(topic.id, "topic id"), title: text(topic.title, "topic title"), prompt: text(topic.prompt, "prompt") },
    transcript: text(r.transcript, "transcript"),
    metrics: {
      duration_ms: int(metrics.duration_ms, "duration_ms"),
      speech_ms: int(metrics.speech_ms, "speech_ms"),
      word_count: int(metrics.word_count, "word_count"),
      words_per_minute: nullableInt(metrics.words_per_minute, "words_per_minute"),
      filler_count: int(metrics.filler_count, "filler_count"),
      long_pause_count: int(metrics.long_pause_count, "long_pause_count"),
      longest_pause_ms: int(metrics.longest_pause_ms, "longest_pause_ms"),
    },
    used_hint_ids: ids(r.used_hint_ids, "used_hint_ids"),
    hint_count: int(r.hint_count, "hint_count"),
    feedback_status: oneOf(r.feedback_status, ["ready", "unavailable"] as const, "feedback_status"),
    summary: nullableText(r.summary, "summary"),
    strengths: list(r.strengths, "strengths", (entry) => text(entry, "strength")),
    corrections: list(r.corrections, "corrections", (entry) => {
      const c = obj(entry, "correction");
      return {
        quote: text(c.quote, "quote"),
        better: text(c.better, "better"),
        explanation: text(c.explanation, "explanation"),
        kind: oneOf(c.kind, CORRECTION_KINDS, "correction kind"),
      };
    }),
    missed_opportunities: list(r.missed_opportunities, "missed_opportunities", (entry) => {
      const m = obj(entry, "missed opportunity");
      return { hint_id: text(m.hint_id, "hint id"), text: text(m.text, "hint text"), example: text(m.example, "example") };
    }),
    on_topic: r.on_topic === null || r.on_topic === undefined ? null
      : typeof r.on_topic === "boolean" ? r.on_topic : fail("Invalid on_topic"),
    pronunciation,
  };
}
