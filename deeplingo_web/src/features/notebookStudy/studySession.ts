import type { ExampleSentence } from "../words/wordsModels";
import type { NotebookScope, StudyWord } from "./studyTypes";

// Choosing what a study session asks. Everything here is pure: the screens hold the state and the API calls.

export type ExtraType = "match" | "order" | "write" | "speak";

export interface StudyDisplay {
  showAnswer: boolean;
  images: boolean;
  reading: boolean;
}

/** What the setup sheet hands to the practice screen through router state. */
export interface PracticeRouteState {
  conceptIds: string[];
  types: ExtraType[];
  display: StudyDisplay;
  /** The server-graded review to offer at the end, when a schedule type was also on. */
  reviewHref: string | null;
}

export const MAX_REVIEW_WORDS = 50;
export const MAX_QUESTIONS = 20;
const MIN_SENTENCE_PARTS = 3;
const MAX_SENTENCE_PARTS = 12;

export const isNotebookScope = (scope: NotebookScope) => scope !== "all" && !/^level-[0-4]$/.test(scope);

export function scopeHref(scope: NotebookScope): string {
  if (scope === "all") return "/words";
  return isNotebookScope(scope) ? `/words/lists/${encodeURIComponent(scope)}` : "/words/lists";
}

export const scopePath = (scope: NotebookScope, screen: "flashcards" | "writing" | "practice") =>
  `/notebook/${encodeURIComponent(scope)}/${screen}`;

/**
 * The server accepts at most 50 chosen words. When more are chosen and they are the whole of a notebook or of all
 * words, leaving the filter out reviews exactly those words; a level has no server scope, so it keeps the first 50.
 */
// "both" runs Multiple choice first, then Fill in the blank on the same words: each keeps its own schedule.
export function reviewHref(scope: NotebookScope, conceptIds: string[], kind: "mcq" | "cloze" | "both", wholeScope: boolean): string {
  const params = new URLSearchParams({ mode: "review" });
  if (kind === "cloze") params.set("question_type", "cloze");
  if (kind === "both") params.set("then", "cloze");
  if (isNotebookScope(scope)) params.set("group_id", scope);
  const unfiltered = wholeScope && conceptIds.length > MAX_REVIEW_WORDS && !/^level-/.test(scope);
  if (!unfiltered) conceptIds.slice(0, MAX_REVIEW_WORDS).forEach((id) => params.append("concept_ids", id));
  return `/review/quick?${params}`;
}

export const reviewIsCapped = (scope: NotebookScope, count: number, wholeScope: boolean) =>
  count > MAX_REVIEW_WORDS && !(wholeScope && !/^level-/.test(scope));

export const shortGloss = (word: StudyWord) => word.gloss?.split(";")[0].trim() ?? "";

export function isPracticeState(value: unknown): value is PracticeRouteState {
  const state = value as PracticeRouteState | null;
  return !!state && Array.isArray(state.conceptIds) && Array.isArray(state.types) && !!state.display;
}

export function shuffled<Item>(items: readonly Item[], random: () => number = Math.random): Item[] {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

// Chinese has no spaces: words when the browser can split them, characters otherwise.
export function sentenceParts(text: string, languageCode: string): string[] {
  if (languageCode.startsWith("zh")) {
    const clean = text.replace(/[\p{P}\p{S}\s]/gu, "");
    if (typeof Intl !== "undefined" && "Segmenter" in Intl) {
      return [...new Intl.Segmenter("zh", { granularity: "word" }).segment(clean)].map((part) => part.segment);
    }
    return [...clean];
  }
  return text.trim().split(/\s+/).map((part) => part.replace(/^\p{P}+|\p{P}+$/gu, "")).filter(Boolean);
}

export const joinParts = (parts: string[], languageCode: string) => parts.join(languageCode.startsWith("zh") ? "" : " ");

/** A typed answer matches regardless of case, spacing or closing punctuation. */
export function typedMatches(typed: string, word: StudyWord): boolean {
  const normal = (value: string) => value.normalize("NFC").trim().replace(/\s+/g, " ").replace(/[\p{P}]+$/u, "").toLowerCase();
  const answer = normal(typed);
  return answer !== "" && (answer === normal(word.text) || (word.traditional !== null && answer === normal(word.traditional)));
}

export interface OrderChip { key: number; text: string }

export type Question =
  | { id: string; kind: "match"; word: StudyWord; left: StudyWord[]; right: StudyWord[] }
  | { id: string; kind: "order"; word: StudyWord; parts: string[]; bank: OrderChip[]; example: ExampleSentence }
  | { id: string; kind: "write"; word: StudyWord }
  | { id: string; kind: "speak"; word: StudyWord };

function pickSentence(word: StudyWord, examples: ExampleSentence[]) {
  return examples
    .map((example) => ({ example, parts: sentenceParts(example.text, word.languageCode) }))
    .filter(({ parts }) => parts.length >= MIN_SENTENCE_PARTS && parts.length <= MAX_SENTENCE_PARTS)
    .sort((a, b) => a.parts.length - b.parts.length)[0] ?? null;
}

function makeQuestion(kind: ExtraType, word: StudyWord, position: number, pool: StudyWord[], scopeWords: StudyWord[],
  examples: Map<string, ExampleSentence[]>, random: () => number): Question | null {
  const id = `${position}:${kind}:${word.conceptId}`;
  if (kind === "speak") return { id, kind, word };
  if (kind === "write") return shortGloss(word) ? { id, kind, word } : null;
  if (kind === "order") {
    const sentence = pickSentence(word, examples.get(word.conceptId) ?? []);
    if (!sentence) return null;
    const chips = sentence.parts.map((text, key) => ({ key, text }));
    let bank = shuffled(chips, random);
    for (let tries = 0; tries < 5 && bank.every((chip, i) => chip.text === sentence.parts[i]); tries += 1) bank = shuffled(chips, random);
    return { id, kind, word, parts: sentence.parts, bank, example: sentence.example };
  }
  if (!shortGloss(word)) return null;
  // Words the learner chose come first; distinct meanings keep every pair answerable.
  const seen = new Set([shortGloss(word)]);
  const left = [word];
  for (const other of [...shuffled(pool, random), ...shuffled(scopeWords, random)]) {
    if (left.length === 4) break;
    const gloss = shortGloss(other);
    if (gloss && !seen.has(gloss)) { seen.add(gloss); left.push(other); }
  }
  return left.length < 2 ? null : { id, kind, word, left, right: shuffled(left, random) };
}

/** Each word takes the next type in turn; a word that cannot make that type tries the others, or is left out. */
export function buildQuestions(pool: StudyWord[], scopeWords: StudyWord[], types: ExtraType[],
  examples: Map<string, ExampleSentence[]>, random: () => number = Math.random): Question[] {
  if (pool.length === 0 || types.length === 0) return [];
  const count = Math.min(MAX_QUESTIONS, Math.max(pool.length, types.length));
  const questions: Question[] = [];
  for (let position = 0; position < count; position += 1) {
    const word = pool[position % pool.length];
    for (let offset = 0; offset < types.length; offset += 1) {
      const question = makeQuestion(types[(position + offset) % types.length], word, position, pool, scopeWords, examples, random);
      if (question) { questions.push(question); break; }
    }
  }
  return questions;
}
