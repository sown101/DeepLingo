import { ApiError } from "../../lib/api/errors";
import { parsePlanItem, type PlanItem } from "../plan/planModels";
import { parseAnalysisReference, type AnalysisReference } from "./sessionAnalysisModels";
import type { OpeningChoice } from "./realtimeClient";

export interface CompanionFeedback { analysis?: AnalysisReference; weak_words: string[] }

export function parseCompanionFeedback(value: unknown): CompanionFeedback {
  const r = obj(value, "conversation feedback");
  const weak = r.weak_words ?? [];
  if (!Array.isArray(weak) || weak.length > 6 || weak.some(word => typeof word !== "string" || !word.trim() || word.length > 200)) fail("Invalid pronunciation feedback");
  const analysis = parseAnalysisReference(r.analysis);
  if (r.analysis != null && !analysis) fail("Invalid speaking analysis");
  return { analysis, weak_words: weak as string[] };
}

// Voice companion turn. Practice only: the backend builds the context,
// validates the model turn and returns text, hints and reply audio. Nothing here
// is learner state, and the client never decides correctness.

export type CompanionEntry = "video" | "review" | "home";
export type CompanionNext = "continue" | "retry" | "close";

export interface RoleplayScenario { id: string; title: string; context: string; roles: [string, string]; goals: [string, string] }
export function parseRoleplayScenarios(raw: unknown): RoleplayScenario[] {
  if (!Array.isArray(raw) || raw.length > 30) fail("Invalid situations");
  const ids = new Set<string>();
  return raw.map(value => {
    const r = obj(value, "situation"), id = text(r.id, "situation id");
    if (!/^[a-z][a-z0-9-]{0,39}$/.test(id) || ids.has(id)) fail("Invalid situation id");
    ids.add(id);
    function pair(value: unknown): [string, string] {
      if (!Array.isArray(value) || value.length !== 2) fail("Invalid situation roles");
      return [text(value[0], "role"), text(value[1], "role")];
    }
    return { id, title: text(r.title, "title"), context: text(r.context, "context"), roles: pair(r.roles), goals: pair(r.goals) };
  });
}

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

export interface CompanionTurn extends CompanionFeedback {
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
  looked_up: LookedUpWord[];
  /** Next steps added to today's plan when the conversation ended. */
  follow_ups: PlanItem[];
  practice_suggestion: PracticeSuggestion | null;
  /** The learner hesitated: the server opens its hint ladder at this step (1-3) without a tap. */
  auto_hint_level: 1 | 2 | 3 | null;
  /** Practice this turn added to the learner's notebook (a corrected grammar point). */
  study_request: { kind: "grammar_redo" | "word_review"; item: string; title: string | null } | null;
  /** What the agent offers when no topic was chosen: it greets, asks what the learner wants and picks nothing. */
  choices: OpeningChoice[];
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

function hintLevel(value: unknown): 1 | 2 | 3 {
  if (value !== 1 && value !== 2 && value !== 3) fail("Invalid hint level");
  return value;
}

function openingChoices(raw: unknown): OpeningChoice[] {
  if (!Array.isArray(raw)) fail("Invalid choices");
  return raw.slice(0, 4).map((value) => {
    const c = obj(value, "choice");
    return { id: oneOf(c.id, ["video", "words", "roleplay", "free"] as const, "choice"),
             count: c.count == null ? null : int(c.count, "choice count") };
  });
}

function studyRequest(raw: unknown): CompanionTurn["study_request"] {
  const r = obj(raw, "study request");
  return { kind: oneOf(r.kind, ["grammar_redo", "word_review"] as const, "study request kind"),
           item: text(r.item, "study request item"), title: nullableText(r.title, "study request title") };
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
    ...parseCompanionFeedback(r),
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
    // Older backends omit looked_up (before the dictionary lookup tool): no lookups.
    looked_up: r.looked_up == null ? [] : lookedUp(r.looked_up),
    follow_ups: r.follow_ups == null ? [] : followUps(r.follow_ups),
    // Older backends omit it (before M1 S3): no suggestion.
    practice_suggestion: r.practice_suggestion == null ? null : practiceSuggestion(r.practice_suggestion),
    auto_hint_level: r.auto_hint_level == null ? null : hintLevel(r.auto_hint_level),
    study_request: r.study_request == null ? null : studyRequest(r.study_request),
    choices: r.choices == null ? [] : openingChoices(r.choices),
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

// FR-3.11: the separate, default-off consent to keep spoken turns as text, and the kept turns.
export type TranscriptConsent = AgentConsent & { active: boolean };
export type TranscriptWordScore = { word: string; accuracy: number; error_type: string };
export type TranscriptGrammarError = { quote: string; suggestion: string; note: string | null; error_type: string | null };
export type KeptTranscript = {
  id: string;
  session_id: string;
  language_code: string;
  topic: string | null;
  assistance_level: number;
  agent_text: string | null;
  learner_text: string;
  recognized_text: string | null;
  word_scores: TranscriptWordScore[];
  grammar_errors: TranscriptGrammarError[];
  occurred_at: string;
};
export type TranscriptPage = { transcripts: KeptTranscript[]; next_before: string | null };

export function parseTranscriptConsent(raw: unknown): TranscriptConsent {
  const r = obj(raw, "transcript consent");
  if (typeof r.active !== "boolean") fail("Invalid transcript consent");
  return { ...parseAgentConsent(raw), active: r.active };
}

function list(value: unknown, what: string): unknown[] {
  if (!Array.isArray(value)) fail(`Invalid ${what}`);
  return value;
}

export function parseTranscriptPage(raw: unknown): TranscriptPage {
  const r = obj(raw, "transcripts");
  return {
    next_before: nullableText(r.next_before, "transcript cursor"),
    transcripts: list(r.transcripts, "transcripts").map((entry) => {
      const t = obj(entry, "transcript");
      const id = text(t.id, "transcript id");
      if (!UUID_RE.test(id)) fail("Invalid transcript id");
      return {
        id,
        session_id: text(t.session_id, "transcript session"),
        language_code: text(t.language_code, "transcript language"),
        topic: nullableText(t.topic, "transcript topic"),
        assistance_level: int(t.assistance_level, "assistance level"),
        agent_text: nullableText(t.agent_text, "agent turn"),
        learner_text: text(t.learner_text, "learner turn"),
        recognized_text: nullableText(t.recognized_text, "recognized text"),
        word_scores: list(t.word_scores, "word scores").map((value) => {
          const w = obj(value, "word score");
          if (typeof w.accuracy !== "number" || !Number.isFinite(w.accuracy)) fail("Invalid word score");
          return { word: text(w.word, "scored word"), accuracy: w.accuracy, error_type: text(w.error_type, "word error") };
        }),
        grammar_errors: list(t.grammar_errors, "grammar errors").map((value) => {
          const g = obj(value, "grammar error");
          return {
            quote: text(g.quote, "error quote"),
            suggestion: text(g.suggestion, "error suggestion"),
            note: nullableText(g.note, "error note"),
            error_type: nullableText(g.error_type, "error type"),
          };
        }),
        occurred_at: text(t.occurred_at, "transcript time"),
      };
    }),
  };
}
