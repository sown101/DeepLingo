// The review engine's wire format (backend practice module). The client only ever sees prompts; answers are graded
// on the server, and a malformed response is rejected rather than shown.

export const EXERCISE_TYPES = ["flashcard", "choice", "listening", "cloze", "pronunciation", "writing"] as const;
export type ExerciseType = (typeof EXERCISE_TYPES)[number];
export type ReviewMode = ExerciseType | "mixed";
export const REVIEW_MODES: readonly ReviewMode[] = ["mixed", ...EXERCISE_TYPES];

export interface Deck { languageCode: string; dueCount: number; newCount: number; totalCount: number }

export interface SentenceView { text: string; origin: "video" | "example"; libraryItemId: string | null; startMs: number | null }

export type Exercise =
  | { type: "flashcard"; text: string; reading: string | null; meaning: string | null; sentence: SentenceView | null }
  | { type: "choice"; text: string; reading: string | null; sentence: string | null; options: string[] }
  | { type: "listening"; options: string[] }
  | { type: "cloze"; sentence: string; meaning: string | null; source: SentenceView }
  | { type: "pronunciation"; text: string; reading: string | null; meaning: string | null }
  | { type: "writing"; script: "strokes"; characters: string; reading: string | null; meaning: string | null }
  | { type: "writing"; script: "letters"; length: number; meaning: string };

export interface ReviewCard { conceptId: string; text: string; reading: string | null; isNew: boolean; exercise: Exercise }

export interface DueCards { languageCode: string; dueCount: number; newCount: number; cards: ReviewCard[] }

export interface AnswerResult {
  conceptId: string;
  correct: boolean;
  outcome: string | null;
  grade: "again" | "hard" | "good" | "easy" | null;
  scheduled: boolean;
  nextReviewAt: string | null;
  expected: string;
  duplicate: boolean;
}

export type Answer =
  | { option: string }
  | { dont_know: true }
  | { text: string; mistakes?: number; ignore_accents?: boolean }
  | { rating: "again" | "hard" | "good" | "easy" };

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const isText = (value: unknown): value is string => typeof value === "string" && value.length > 0;
const isCount = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const optionalText = (value: unknown): string | null => (typeof value === "string" && value.length > 0 ? value : null);
const fail = (what: string): never => { throw new Error(`Invalid review response: ${what}`); };

export function parseDecks(raw: unknown): Deck[] {
  if (!isObject(raw) || !Array.isArray(raw.decks)) return fail("decks");
  return raw.decks.map((deck) => {
    if (!isObject(deck) || !isText(deck.language_code) || !isCount(deck.due_count) || !isCount(deck.new_count)
      || !isCount(deck.total_count)) return fail("deck");
    return { languageCode: deck.language_code, dueCount: deck.due_count, newCount: deck.new_count, totalCount: deck.total_count };
  });
}

function parseSentence(raw: unknown): SentenceView | null {
  if (raw === null || raw === undefined) return null;
  if (!isObject(raw) || !isText(raw.text) || (raw.origin !== "video" && raw.origin !== "example")) return fail("sentence");
  return { text: raw.text, origin: raw.origin, libraryItemId: optionalText(raw.library_item_id),
    startMs: typeof raw.start_ms === "number" ? raw.start_ms : null };
}

function parseOptions(raw: unknown): string[] {
  if (!Array.isArray(raw) || raw.length < 2 || !raw.every(isText) || new Set(raw).size !== raw.length) return fail("options");
  return raw;
}

export function parseExercise(raw: unknown): Exercise {
  if (!isObject(raw) || !isObject(raw.prompt)) return fail("exercise");
  const prompt = raw.prompt;
  switch (raw.type) {
    case "flashcard":
      if (!isText(prompt.text)) return fail("flashcard");
      return { type: "flashcard", text: prompt.text, reading: optionalText(prompt.reading), meaning: optionalText(prompt.meaning),
        sentence: parseSentence(prompt.sentence) };
    case "choice":
      if (!isText(prompt.text)) return fail("choice");
      return { type: "choice", text: prompt.text, reading: optionalText(prompt.reading), sentence: optionalText(prompt.sentence),
        options: parseOptions(prompt.options) };
    case "listening":
      return { type: "listening", options: parseOptions(prompt.options) };
    case "cloze": {
      const source = parseSentence(prompt.source);
      if (!isText(prompt.sentence) || !source) return fail("cloze");
      return { type: "cloze", sentence: prompt.sentence, meaning: optionalText(prompt.meaning), source };
    }
    case "pronunciation":
      if (!isText(prompt.text)) return fail("pronunciation");
      return { type: "pronunciation", text: prompt.text, reading: optionalText(prompt.reading), meaning: optionalText(prompt.meaning) };
    case "writing":
      if (prompt.script === "strokes" && isText(prompt.characters)) {
        return { type: "writing", script: "strokes", characters: prompt.characters, reading: optionalText(prompt.reading),
          meaning: optionalText(prompt.meaning) };
      }
      if (prompt.script === "letters" && isCount(prompt.length) && isText(prompt.meaning)) {
        return { type: "writing", script: "letters", length: prompt.length, meaning: prompt.meaning };
      }
      return fail("writing");
    default:
      return fail("exercise type");
  }
}

export function parseDue(raw: unknown): DueCards {
  if (!isObject(raw) || !isText(raw.language_code) || !isCount(raw.due_count) || !isCount(raw.new_count) || !Array.isArray(raw.cards)) {
    return fail("due");
  }
  const cards = raw.cards.map((card) => {
    if (!isObject(card) || !isText(card.concept_id) || !isText(card.text) || typeof card.is_new !== "boolean") return fail("card");
    return { conceptId: card.concept_id, text: card.text, reading: optionalText(card.reading), isNew: card.is_new,
      exercise: parseExercise(card.exercise) };
  });
  return { languageCode: raw.language_code, dueCount: raw.due_count, newCount: raw.new_count, cards };
}

export function parseAnswer(raw: unknown, conceptId: string): AnswerResult {
  if (!isObject(raw) || raw.concept_id !== conceptId || typeof raw.correct !== "boolean" || typeof raw.scheduled !== "boolean"
    || typeof raw.expected !== "string" || typeof raw.duplicate !== "boolean") return fail("answer");
  const grade = raw.grade === "again" || raw.grade === "hard" || raw.grade === "good" || raw.grade === "easy" ? raw.grade : null;
  return { conceptId, correct: raw.correct, outcome: optionalText(raw.outcome), grade, scheduled: raw.scheduled,
    nextReviewAt: optionalText(raw.next_review_at), expected: raw.expected, duplicate: raw.duplicate };
}

/** A review session's id for "one schedule change per card per pass". */
export function newPassId(): string {
  return `pass-${crypto.randomUUID()}`;
}

export function newEventId(): string {
  return crypto.randomUUID();
}

export const isStrokeLanguage = (languageCode: string) => /^(zh|ja)\b/i.test(languageCode);

// --- Grammar ---------------------------------------------------------------------------------------------------

export interface GrammarLesson { summary: string; rules: string[]; examples: { text: string; meaning: string }[]; mistakes?: { wrong: string; right: string; why: string }[] }
export interface GrammarPoint {
  key: string; title: string; topicKey: string; lesson: GrammarLesson | null; exerciseCount: number;
  attempts: number; correctCount: number; incorrectCount: number; lessonLearnedAt: string | null;
}
export interface GrammarRedo { requestId: string; grammarKey: string; title: string; level: string | null; reason: string | null }
export interface GrammarOverview {
  languageCode: string; levels: string[]; level: string | null; topics: { key: string; title: string }[];
  points: GrammarPoint[]; redo: GrammarRedo[];
}
export interface GrammarExercise { id: string; grammarKey: string; prompt: string; options: { id: string; text: string }[] }
export interface GrammarGrade { exerciseId: string; correct: boolean; correctOptionId: string; explanation: string; redoClosed: number }

function parseLesson(raw: unknown): GrammarLesson | null {
  if (raw === null || raw === undefined) return null;
  if (!isObject(raw) || !isText(raw.summary) || !Array.isArray(raw.rules) || !raw.rules.every(isText) || !Array.isArray(raw.examples)
    || !raw.examples.every((item) => isObject(item) && isText(item.text) && isText(item.meaning))) return fail("lesson");
  const mistakes = Array.isArray(raw.mistakes) && raw.mistakes.every((item) => isObject(item) && isText(item.wrong) && isText(item.right) && isText(item.why))
    ? raw.mistakes as GrammarLesson["mistakes"] : [];
  return { summary: raw.summary, rules: raw.rules, examples: raw.examples as GrammarLesson["examples"], mistakes };
}

export function parseGrammarOverview(raw: unknown): GrammarOverview {
  if (!isObject(raw) || !isText(raw.language_code) || !Array.isArray(raw.levels) || !raw.levels.every(isText)
    || !Array.isArray(raw.topics) || !Array.isArray(raw.points) || !Array.isArray(raw.redo)) return fail("grammar");
  const topics = raw.topics.map((topic) => {
    if (!isObject(topic) || !isText(topic.key) || !isText(topic.title)) return fail("topic");
    return { key: topic.key, title: topic.title };
  });
  const points = raw.points.map((point): GrammarPoint => {
    if (!isObject(point) || !isText(point.key) || !isText(point.title) || !isText(point.topic_key) || !isCount(point.attempts)
      || !isCount(point.correct_count) || !isCount(point.incorrect_count) || !isCount(point.exercise_count)) return fail("point");
    return { key: point.key, title: point.title, topicKey: point.topic_key, lesson: parseLesson(point.lesson), exerciseCount: point.exercise_count,
      attempts: point.attempts, correctCount: point.correct_count, incorrectCount: point.incorrect_count,
      lessonLearnedAt: optionalText(point.lesson_learned_at) };
  });
  const redo = raw.redo.map((item): GrammarRedo => {
    if (!isObject(item) || !isText(item.request_id) || !isText(item.grammar_key) || !isText(item.title)) return fail("redo");
    return { requestId: item.request_id, grammarKey: item.grammar_key, title: item.title, level: optionalText(item.level),
      reason: optionalText(item.reason) };
  });
  return { languageCode: raw.language_code, levels: raw.levels, level: optionalText(raw.level), topics, points, redo };
}

export function parseGrammarExercises(raw: unknown): GrammarExercise[] {
  if (!isObject(raw) || !Array.isArray(raw.exercises)) return fail("exercises");
  return raw.exercises.map((item) => {
    if (!isObject(item) || !isText(item.id) || !isText(item.grammar_key) || !isText(item.prompt) || !Array.isArray(item.options)
      || item.options.length < 2 || !item.options.every((option) => isObject(option) && isText(option.id) && isText(option.text))) return fail("exercise");
    return { id: item.id, grammarKey: item.grammar_key, prompt: item.prompt, options: item.options as { id: string; text: string }[] };
  });
}

export function parseGrammarGrade(raw: unknown, exercise: GrammarExercise): GrammarGrade {
  if (!isObject(raw) || raw.exercise_id !== exercise.id || typeof raw.correct !== "boolean" || !isText(raw.explanation)
    || !exercise.options.some((option) => option.id === raw.correct_option_id)) return fail("grammar grade");
  return { exerciseId: exercise.id, correct: raw.correct, correctOptionId: raw.correct_option_id as string, explanation: raw.explanation,
    redoClosed: isCount(raw.redo_closed) ? raw.redo_closed : 0 };
}
