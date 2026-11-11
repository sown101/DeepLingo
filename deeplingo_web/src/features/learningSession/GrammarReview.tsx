import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { useT } from "../../i18n/i18n";

type Question = { id: string; grammar_key: string; prompt: string; options: { id: string; text: string }[] };
type Lesson = { summary: string; rules: string[]; examples: { text: string; meaning: string }[];
  mistakes?: { wrong: string; right: string; why: string }[] };
type Catalog = { language: string; support_language: string; levels: string[]; bank_hash: string | null;
  topics: { key: string; title: string }[];
  points: { key: string; title: string; topic_key: string; correct_count: number; incorrect_count: number; lesson?: Lesson }[];
  questions: Question[] };
type Grade = { attempt_id: string; question_id: string; is_correct: boolean; correct_option_id: string; explanation: string };
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown): v is string => typeof v === "string" && v.length > 0;
const count = (v: unknown) => typeof v === "number" && Number.isSafeInteger(v) && v >= 0;

export function parseGrammarCatalog(value: unknown): Catalog {
  if (!object(value) || !text(value.language) || !text(value.support_language)
    || !(value.bank_hash === null || typeof value.bank_hash === "string" && /^[0-9a-f]{64}$/.test(value.bank_hash))
    || !Array.isArray(value.levels) || !value.levels.every(text)
    || !Array.isArray(value.topics) || !value.topics.every(t => object(t) && text(t.key) && text(t.title))
    || !Array.isArray(value.points) || !value.points.every(p => object(p) && text(p.key) && text(p.title)
      && text(p.topic_key) && count(p.correct_count) && count(p.incorrect_count))
    || !Array.isArray(value.questions) || !value.questions.every(q => object(q) && text(q.id) && text(q.grammar_key)
      && text(q.prompt) && Array.isArray(q.options) && q.options.length === 4
      && q.options.every(o => object(o) && text(o.id) && text(o.text))
      && new Set(q.options.map(o => o.id)).size === 4)) throw new Error("Invalid grammar review response");
  return value as Catalog;
}

export type GrammarCatalog = Catalog;

// The grammar practice state, shared by the review screen and the notebook's Grammar tab.
export function useGrammarPractice(scope = "current") {
  const { client } = useContainer();
  const [level, setLevel] = useState("");
  const catalog = useQuery({ queryKey: ["grammar-review", scope, level], queryFn: async () =>
    parseGrammarCatalog(await client.get<unknown>("/learner/me/grammar-review", level ? { query: { level } } : undefined)), retry: false });
  const [batch, setBatch] = useState<Catalog | null>(null);
  const [index, setIndex] = useState(0);
  const [attempt, setAttempt] = useState(() => crypto.randomUUID());
  const [choice, setChoice] = useState("");
  const [grade, setGrade] = useState<Grade | null>(null);
  const question = batch?.questions[index];
  const topics = new Map((catalog.data?.topics ?? []).map(topic => [topic.key, topic.title]));
  const practised = (catalog.data?.points ?? []).filter(point => point.correct_count + point.incorrect_count > 0).length;
  const start = useMutation({ mutationFn: async (point?: string) => {
    const query: Record<string, string> = { level: level || catalog.data!.levels[0] };
    if (point) query.grammar_key = point;
    return parseGrammarCatalog(await client.get<unknown>("/learner/me/grammar-review", { query }));
  }, onSuccess: data => { setBatch(data); setIndex(0); setChoice(""); setGrade(null); setAttempt(crypto.randomUUID()); } });
  const answer = useMutation({ mutationFn: async () => {
    const raw = await client.post<unknown>("/learner/me/grammar-review/answers", {
      question_id: question!.id, selected_option_id: choice, attempt_id: attempt, bank_hash: batch!.bank_hash,
    });
    if (!object(raw) || raw.attempt_id !== attempt || raw.question_id !== question!.id
      || typeof raw.is_correct !== "boolean" || !text(raw.explanation)
      || !question!.options.some(o => o.id === raw.correct_option_id)) throw new Error("Invalid grammar grade");
    return raw as Grade;
  }, onSuccess: data => { setGrade(data); void catalog.refetch(); } });
  function next() { setIndex(value => value + 1); setChoice(""); setGrade(null); setAttempt(crypto.randomUUID()); answer.reset(); }
  const shownLevel = level || catalog.data?.levels[0] || "";
  function leave() { setBatch(null); answer.reset(); }
  return { catalog, level: shownLevel, setLevel, batch, index, question, choice, setChoice, grade, start, answer, next, leave, topics, practised };
}

export type GrammarPractice = ReturnType<typeof useGrammarPractice>;

// `leaveButton` is off where the page has its own way back.
export function GrammarQuestion({ practice, leaveButton = true }: { practice: GrammarPractice; leaveButton?: boolean }) {
  const t = useT();
  const { batch, index, question, choice, setChoice, grade, answer, next, leave } = practice;
  if (!batch) return null;
  if (!question) return <div role="status"><p>{t("Practice round complete.")}</p>
    <button className="dl-btn dl-btn--secondary" onClick={leave}>{t("Choose another set")}</button></div>;
  return <div className="card stack grammar-question">
    <p className="small muted">{t("Question {n}/{total}", { n: index + 1, total: batch.questions.length })}</p><p>{question.prompt}</p>
    <fieldset className="grammar-options" disabled={answer.isPending || answer.isError || !!grade}><legend>{t("Choose an answer")}</legend>
      {question.options.map(o => <label key={o.id} className="grammar-option" data-result={grade ? o.id === grade.correct_option_id ? "correct" : o.id === choice ? "incorrect" : undefined : undefined}><input type="radio" name="grammar-choice"
        value={o.id} checked={choice === o.id} onChange={() => setChoice(o.id)} />{o.text}</label>)}
    </fieldset>
    {!grade ? <button className="dl-btn dl-btn--primary" disabled={!choice || answer.isPending} onClick={() => answer.mutate()}>{t("Check")}</button> : null}
    {answer.isError ? <p role="alert">{t("The result was not received. Press Check to send it again.")}</p> : null}
    {grade ? <div role="status" className="stack grammar-feedback"><strong>{grade.is_correct ? t("Correct") : t("Not quite")}</strong>
      <p>{t("Answer: {answer}", { answer: question.options.find(o => o.id === grade.correct_option_id)?.text ?? "" })}</p><p>{grade.explanation}</p>
      <button className="dl-btn dl-btn--primary" onClick={next}>{t("Next question")}</button></div> : null}
    {leaveButton ? <button className="dl-btn dl-btn--plain" disabled={answer.isPending} onClick={leave}>{t("Choose another set")}</button> : null}
  </div>;
}
