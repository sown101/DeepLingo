import { ApiError } from "../../lib/api/errors";
import { parsePlanItem, type PlanItem } from "../plan/planModels";

// Voice companion turn. Practice only: the backend builds the context,
// validates the model turn and returns text, hints and reply audio. Nothing here
// is learner state, and the client never decides correctness.

export type CompanionEntry = "video" | "review" | "home";
export type CompanionNext = "continue" | "retry" | "close";
export type MemoryStatus = "ask" | "on" | "off";

export interface CompanionItem {
  id: string;
  text: string;
  meaning: string | null;
}

export interface CompanionHints {
  question: string | null;
  items: CompanionItem[];
  frame: { frame: string; reason: string } | null;
  model_sentence: string | null;
}

export interface CompanionCorrection {
  quote: string;
  suggestion: string;
  note: string;
}

/** A word the companion looked up: dictionary text with its source, not model text. */
export interface LookedUpWord {
  word: string;
  headword: string;
  senses: { text: string; part_of_speech: string | null }[];
  source_name: string | null;
  source_license: string | null;
  source_url: string | null;
}

// M1 S3: the companion suggests one practice tool on one line of the study region. It is only
// a suggestion: the client opens the tool when the learner asks for it.
export interface PracticeSuggestion {
  tool: "dictation" | "shadowing";
  segment_id: string;
  start_ms: number;
  end_ms: number;
  reason: string;
}

export interface CompanionTurn {
  session_ticket: string | null;
  turn: number;
  max_turns: number;
  finished: boolean;
  language_code: string;
  support_language_code: string;
  entry: CompanionEntry;
  library_item_id: string | null;
  topic: string;
  learner_transcript: string | null;
  reply: string;
  reply_support: string;
  hints: CompanionHints;
  correction: CompanionCorrection | null;
  used_items: CompanionItem[];
  next: CompanionNext;
  audio: { mime_type: string; base64: string } | null;
  memory_status: MemoryStatus;
  looked_up: LookedUpWord[];
  /** Notes the companion read for this conversation; opening turn only. */
  memory_used: { id: string; kind: MemoryKind; text: string }[];
  /** Next steps added to today's plan when the conversation ended. */
  follow_ups: PlanItem[];
  practice_suggestion: PracticeSuggestion | null;
}

export type MemoryKind = "interest" | "recurring_error" | "practised_item" | "preference" | "session_summary";

export interface MemoryNote {
  id: string;
  language_code: string;
  kind: MemoryKind;
  text: string;
  example_quote: string | null;
  usage_count: number;
}

export interface CompanionMemory {
  status: MemoryStatus;
  notes: MemoryNote[];
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const AUDIO_TYPES = ["audio/mpeg", "audio/wav", "audio/ogg"] as const;
const BASE64_RE = /^[A-Za-z0-9+/]+={0,2}$/;

function fail(message: string): never {
  throw new ApiError("parse", null, { message });
}

function obj(value: unknown, what: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail(`Invalid ${what}`);
  return value as Record<string, unknown>;
}

function text(value: unknown, what: string): string {
  if (typeof value !== "string" || value.trim().length === 0) fail(`Invalid ${what}`);
  return value;
}

function nullableText(value: unknown, what: string): string | null {
  return value == null ? null : text(value, what);
}

function int(value: unknown, what: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) fail(`Invalid ${what}`);
  return value;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[], what: string): T {
  if (typeof value !== "string" || !(allowed as readonly string[]).includes(value)) fail(`Invalid ${what}`);
  return value as T;
}

function items(value: unknown, what: string): CompanionItem[] {
  if (!Array.isArray(value)) fail(`Invalid ${what}`);
  return value.map((raw) => {
    const r = obj(raw, what);
    return { id: text(r.id, "item id"), text: text(r.text, "item text"), meaning: nullableText(r.meaning, "item meaning") };
  });
}

export function parseCompanionTurn(raw: unknown): CompanionTurn {
  const r = obj(raw, "companion turn");
  const finished = r.finished;
  if (typeof finished !== "boolean") fail("Invalid finished");
  const ticket = nullableText(r.session_ticket, "session ticket");
  // A running session must carry a ticket; a finished one must not.
  if (finished === (ticket !== null)) fail("Invalid session state");
  const turn = int(r.turn, "turn");
  const maxTurns = int(r.max_turns, "max turns");
  if (maxTurns === 0 || turn > maxTurns) fail("Invalid turn");
  const libraryItem = nullableText(r.library_item_id, "library item");
  if (libraryItem !== null && !UUID_RE.test(libraryItem)) fail("Invalid library item");

  const h = obj(r.hints, "hints");
  const frame = h.frame == null ? null : obj(h.frame, "frame");
  const c = r.correction == null ? null : obj(r.correction, "correction");
  const a = r.audio == null ? null : obj(r.audio, "audio");
  const audioStatus = oneOf(r.audio_status, ["ready", "unavailable"] as const, "audio status");
  if ((audioStatus === "ready") !== (a !== null)) fail("Invalid audio");
  const audio = a
    ? { mime_type: oneOf(a.mime_type, AUDIO_TYPES, "audio type"), base64: text(a.base64, "audio") }
    : null;
  if (audio && !BASE64_RE.test(audio.base64)) fail("Invalid audio");

  return {
    session_ticket: ticket,
    turn,
    max_turns: maxTurns,
    finished,
    language_code: text(r.language_code, "language"),
    support_language_code: text(r.support_language_code, "support language"),
    entry: oneOf(r.entry, ["video", "review", "home"] as const, "entry"),
    library_item_id: libraryItem,
    topic: text(r.topic, "topic"),
    learner_transcript: nullableText(r.learner_transcript, "transcript"),
    reply: text(r.reply, "reply"),
    reply_support: text(r.reply_support, "reply support"),
    hints: {
      question: nullableText(h.question, "hint question"),
      items: items(h.items, "hint items"),
      frame: frame ? { frame: text(frame.frame, "frame"), reason: text(frame.reason, "frame reason") } : null,
      model_sentence: nullableText(h.model_sentence, "model sentence"),
    },
    correction: c
      ? { quote: text(c.quote, "quote"), suggestion: text(c.suggestion, "suggestion"), note: text(c.note, "note") }
      : null,
    used_items: items(r.used_items, "used items"),
    next: oneOf(r.next, ["continue", "retry", "close"] as const, "next"),
    audio,
    // Older backends omit memory: treat it as off.
    memory_status: r.memory_status == null ? "off" : oneOf(r.memory_status, MEMORY_STATUSES, "memory status"),
    // Older backends omit looked_up (before the dictionary lookup tool): no lookups.
    looked_up: r.looked_up == null ? [] : lookedUp(r.looked_up),
    memory_used: r.memory_used == null ? [] : memoryUsed(r.memory_used),
    follow_ups: r.follow_ups == null ? [] : followUps(r.follow_ups),
    // Older backends omit it (before M1 S3): no suggestion.
    practice_suggestion: r.practice_suggestion == null ? null : practiceSuggestion(r.practice_suggestion),
  };
}

function practiceSuggestion(value: unknown): PracticeSuggestion {
  const s = obj(value, "practice suggestion");
  const segment = text(s.segment_id, "suggested segment");
  if (!UUID_RE.test(segment)) fail("Invalid suggested segment");
  const start = int(s.start_ms, "suggested start");
  const end = int(s.end_ms, "suggested end");
  if (end <= start) fail("Invalid suggested time");
  return {
    tool: oneOf(s.tool, ["dictation", "shadowing"] as const, "suggested tool"),
    segment_id: segment,
    start_ms: start,
    end_ms: end,
    reason: text(s.reason, "suggestion reason"),
  };
}

function followUps(value: unknown): PlanItem[] {
  if (!Array.isArray(value)) fail("Invalid follow-ups");
  return value.map(parsePlanItem);
}

function memoryUsed(value: unknown): { id: string; kind: MemoryKind; text: string }[] {
  if (!Array.isArray(value)) fail("Invalid memory used");
  return value.map((raw) => {
    const n = obj(raw, "memory used");
    const id = text(n.id, "memory note id");
    if (!UUID_RE.test(id)) fail("Invalid memory note id");
    return { id, kind: oneOf(n.kind, MEMORY_KINDS, "memory note kind"), text: text(n.text, "memory note text") };
  });
}

function lookedUp(value: unknown): LookedUpWord[] {
  if (!Array.isArray(value)) fail("Invalid looked up words");
  return value.map((raw) => {
    const w = obj(raw, "looked up word");
    if (!Array.isArray(w.senses) || w.senses.length === 0) fail("Invalid looked up senses");
    const url = nullableText(w.source_url, "source url");
    // Only a plain https link is rendered as a link.
    if (url !== null && !/^https:\/\/[^\s"'<>]+$/.test(url)) fail("Invalid source url");
    return {
      word: text(w.word, "looked up word"),
      headword: text(w.headword, "headword"),
      senses: w.senses.map((s) => {
        const sense = obj(s, "sense");
        return { text: text(sense.text, "sense"), part_of_speech: nullableText(sense.part_of_speech, "part of speech") };
      }),
      source_name: nullableText(w.source_name, "source name"),
      source_license: nullableText(w.source_license, "source license"),
      source_url: url,
    };
  });
}

const MEMORY_STATUSES = ["ask", "on", "off"] as const;
const MEMORY_KINDS = ["interest", "recurring_error", "practised_item", "preference", "session_summary"] as const;

export function parseCompanionMemory(raw: unknown): CompanionMemory {
  const r = obj(raw, "companion memory");
  const status = oneOf(r.status, MEMORY_STATUSES, "memory status");
  if (!Array.isArray(r.notes)) fail("Invalid memory notes");
  const notes = r.notes.map((entry) => {
    const n = obj(entry, "memory note");
    const id = text(n.id, "note id");
    if (!UUID_RE.test(id)) fail("Invalid note id");
    return {
      id,
      language_code: text(n.language_code, "note language"),
      kind: oneOf(n.kind, MEMORY_KINDS, "note kind"),
      text: text(n.text, "note text"),
      example_quote: nullableText(n.example_quote, "note quote"),
      usage_count: int(n.usage_count, "note count"),
    };
  });
  if (status !== "on" && notes.length > 0) fail("Memory notes without consent");
  return { status, notes };
}

export type AgentConsent = { status: "ask" | "granted" | "revoked"; decided_at: string | null };
export type AgentSignalKind = "topic" | "goal" | "error_type" | "pace" | "turn_length";
export type AgentSignal = { id: string; language_code: string; kind: AgentSignalKind; code: string; usage_count: number };

export function parseAgentConsent(raw: unknown): AgentConsent {
  const r = obj(raw, "agent consent");
  return {
    status: oneOf(r.status, ["ask", "granted", "revoked"] as const, "consent status"),
    decided_at: nullableText(r.decided_at, "consent time"),
  };
}

export function parseAgentSignals(raw: unknown): AgentSignal[] {
  const r = obj(raw, "agent signals");
  if (!Array.isArray(r.signals)) fail("Invalid agent signals");
  return r.signals.map((entry) => {
    const s = obj(entry, "agent signal");
    const id = text(s.id, "signal id");
    if (!UUID_RE.test(id)) fail("Invalid signal id");
    return {
      id,
      language_code: text(s.language_code, "signal language"),
      kind: oneOf(s.kind, ["topic", "goal", "error_type", "pace", "turn_length"] as const, "signal kind"),
      code: text(s.code, "signal code"),
      usage_count: int(s.usage_count, "signal count"),
    };
  });
}
