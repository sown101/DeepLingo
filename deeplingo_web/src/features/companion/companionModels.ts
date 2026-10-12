import { ApiError } from "../../lib/api/errors";

// Voice companion turn (ADR-018). Practice only: the backend builds the context,
// validates the model turn and returns text, hints and reply audio. Nothing here
// is learner state, and the client never decides correctness.

export type CompanionEntry = "video" | "review" | "home";
export type CompanionNext = "continue" | "retry" | "close";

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
  };
}
