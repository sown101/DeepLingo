import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { SelectField } from "../../design/Controls";
import { useT } from "../../i18n/i18n";

type Question = { id: string; grammar_key: string; prompt: string; options: { id: string; text: string }[] };
type Catalog = { language: string; support_language: string; levels: string[]; bank_hash: string | null;
  topics: { key: string; title: string }[];
  points: { key: string; title: string; topic_key: string; correct_count: number; incorrect_count: number }[];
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

export function GrammarReview({ scope = "current" }: { scope?: string }) {
  const t = useT();
  const { client } = useContainer();
  const catalog = useQuery({ queryKey: ["grammar-review", scope], queryFn: async () =>
    parseGrammarCatalog(await client.get<unknown>("/learner/me/grammar-review")), retry: false });
  const [level, setLevel] = useState("");
  const [topic, setTopic] = useState("");
  const [point, setPoint] = useState("");
  const [batch, setBatch] = useState<Catalog | null>(null);
  const [index, setIndex] = useState(0);
  const [attempt, setAttempt] = useState(() => crypto.randomUUID());
  const [choice, setChoice] = useState("");
  const [grade, setGrade] = useState<Grade | null>(null);
  const question = batch?.questions[index];
  const start = useMutation({ mutationFn: async () => {
    const query: Record<string, string> = { level: level || catalog.data!.levels[0] };
    if (topic) query.topic_key = topic;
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
  return <section className="stack grammar-review" aria-label={t("Grammar review")}>
    {catalog.isPending ? <p role="status">{t("Loading…")}</p> : null}
    {catalog.isError ? <div role="alert">{t("The practice could not be loaded.")} <button className="btn secondary" onClick={() => void catalog.refetch()}>{t("Retry")}</button></div> : null}
    {catalog.data?.levels.length === 0 ? <p>{t("Content for your language is being prepared.")}</p> : null}
    {!batch && !!catalog.data?.levels.length ? <div className="card stack grammar-setup">
      <div className="grammar-filters">
      <SelectField id="grammar-level" label={t("Level")} inset value={level || catalog.data.levels[0]} onChange={e => setLevel(e.target.value)}>
        {catalog.data.levels.map(v => <option key={v}>{v}</option>)}
      </SelectField>
      <SelectField id="grammar-topic" label={t("Grammar group")} inset value={topic} onChange={e => { setTopic(e.target.value); setPoint(""); }}>
        <option value="">{t("All groups")}</option>{catalog.data.topics.map(t => <option key={t.key} value={t.key}>{t.title}</option>)}
      </SelectField>
      <SelectField id="grammar-point" label={t("Grammar point")} inset value={point} onChange={e => setPoint(e.target.value)}>
        <option value="">{t("All points")}</option>{catalog.data.points.filter(p => !topic || p.topic_key === topic).map(p =>
          <option key={p.key} value={p.key}>{p.title}</option>)}
      </SelectField>
      </div>
      <button className="btn primary" disabled={start.isPending} onClick={() => start.mutate()}>{t("Start")}</button>
      {start.isError ? <p role="alert">{t("The questions could not be loaded. Please try again.")}</p> : null}
      <ul className="grammar-points">{catalog.data.points.map(p => <li key={p.key}>{t("{title}: {correct} correct, {wrong} wrong", { title: p.title, correct: p.correct_count, wrong: p.incorrect_count })}</li>)}</ul>
    </div> : null}
    {batch && question ? <div className="card stack grammar-question">
      <p className="small muted">{t("Question {n}/{total}", { n: index + 1, total: batch.questions.length })}</p><p>{question.prompt}</p>
      <fieldset className="grammar-options" disabled={answer.isPending || answer.isError || !!grade}><legend>{t("Choose an answer")}</legend>
        {question.options.map(o => <label key={o.id} className="grammar-option" data-result={grade ? o.id === grade.correct_option_id ? "correct" : o.id === choice ? "incorrect" : undefined : undefined}><input type="radio" name="grammar-choice"
          value={o.id} checked={choice === o.id} onChange={() => setChoice(o.id)} />{o.text}</label>)}
      </fieldset>
      {!grade ? <button className="btn primary" disabled={!choice || answer.isPending} onClick={() => answer.mutate()}>{t("Check")}</button> : null}
      {answer.isError ? <p role="alert">{t("The result was not received. Press Check to send it again.")}</p> : null}
      {grade ? <div role="status" className="stack grammar-feedback"><strong>{grade.is_correct ? t("Correct") : t("Not quite")}</strong>
        <p>{t("Answer: {answer}", { answer: question.options.find(o => o.id === grade.correct_option_id)?.text ?? "" })}</p><p>{grade.explanation}</p>
        <button className="btn primary" onClick={next}>{t("Next question")}</button></div> : null}
      <button className="btn ghost" disabled={answer.isPending} onClick={() => { setBatch(null); answer.reset(); }}>{t("Choose another set")}</button>
    </div> : null}
    {batch && !question ? <div role="status"><p>{t("Practice round complete.")}</p>
      <button className="btn secondary" onClick={() => setBatch(null)}>{t("Choose another set")}</button></div> : null}
  </section>;
}
