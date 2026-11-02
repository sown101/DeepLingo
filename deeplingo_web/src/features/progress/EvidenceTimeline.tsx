import { T, useT } from "../../i18n/i18n";
import type { MyWord } from "../words/wordsModels";
import type { SpeakingHistoryItem } from "./learningProgressModels";

const LIMIT = 5;

// What the learner has actually done with a word: saved it, said it, said it without help. Dates come
// from the speaking sessions already loaded; the rung says a step was reached when its date is not known.
export function evidenceFor(words: MyWord[], sessions: SpeakingHistoryItem[]) {
  const spoke = new Map<string, string>(), alone = new Map<string, string>();
  for (const session of sessions) for (const event of session.events) {
    const earlier = (map: Map<string, string>) => { const known = map.get(event.conceptId); if (!known || session.occurredAt < known) map.set(event.conceptId, session.occurredAt); };
    earlier(spoke);
    if (event.kind === "spontaneous_use") earlier(alone);
  }
  return words.filter(word => word.saved)
    .sort((a, b) => b.rung - a.rung || (b.addedAt ?? "").localeCompare(a.addedAt ?? ""))
    .slice(0, LIMIT)
    .map(word => ({ word, steps: [
      { label: "Saved", done: true, at: word.addedAt },
      { label: "First spoken", done: spoke.has(word.conceptId) || word.rung >= 3, at: spoke.get(word.conceptId) ?? null },
      { label: "Used independently", done: alone.has(word.conceptId) || word.rung >= 4, at: alone.get(word.conceptId) ?? null },
    ] }));
}

export function EvidenceTimeline({ words, sessions }: { words: MyWord[]; sessions: SpeakingHistoryItem[] }) {
  const t = useT();
  const items = evidenceFor(words, sessions);
  const day = (value: string | null) => value ? new Date(value).toLocaleDateString(t("en-US"), { day: "numeric", month: "numeric" }) : "";
  return <section className="stack" aria-labelledby="evidence-title">
    <h2 id="evidence-title"><T>Evidence</T></h2>
    {items.length === 0 ? <p className="muted"><T>No evidence yet. Save a word and talk with Tata to start.</T></p>
      : <div className="progress-evidence">{items.map(({ word, steps }) => <section className="card stack" key={word.conceptId} aria-label={word.text}>
        <div className="stack tight"><strong className="progress-word" lang={word.languageCode}>{word.text}</strong>{word.gloss ? <span className="muted small">{word.gloss}</span> : null}</div>
        <ol className="progress-steps">{steps.map(step => <li key={step.label} className={step.done ? "done" : ""}>
          <span className="progress-step-dot" aria-hidden="true" /><span className="small"><T>{step.label}</T></span>
          <span className="small muted">{step.done ? day(step.at) : t("Not yet")}</span>
        </li>)}</ol>
      </section>)}</div>}
  </section>;
}
