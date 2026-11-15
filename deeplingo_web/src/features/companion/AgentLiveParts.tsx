import { T, useT } from "../../i18n/i18n";
import type { OpeningChoice, RealtimeHint, TurnPronunciation } from "./realtimeClient";

/** The words of one opening choice, in the interface language. */
export function openingChoiceLabel(t: ReturnType<typeof useT>, choice: OpeningChoice): string {
  return choice.id === "video" ? t("Talk about a video part I studied")
    : choice.id === "words" ? t("Practise {count} words due today", { count: String(choice.count ?? "") })
    : choice.id === "roleplay" ? t("Practise a real situation") : t("Chat about a topic I choose");
}

/** What Tata offers when the learner opened it without a topic: tapping one starts that conversation. */
export function OpeningChoices({ choices, onChoose }: { choices: OpeningChoice[]; onChoose: (choice: OpeningChoice) => void }) {
  const t = useT();
  return <div className="agent-choices" role="group" aria-label={t("What would you like to do?")}>
    {choices.map(choice => <button key={choice.id} type="button" className="dl-btn dl-btn--secondary dl-btn--sm"
      onClick={() => onChoose(choice)}>{openingChoiceLabel(t, choice)}</button>)}
  </div>;
}

/** One compact pronunciation note for a turn: the overall number and the words to say again. */
export function PronunciationNote({ score }: { score: TurnPronunciation }) {
  const t = useT();
  return <span className="agent-pron" aria-label={t("Pronunciation")}>
    <strong>{t("Pronunciation {score}", { score: String(score.overall) })}</strong>
    {score.weak_words.length > 0 ? <span>{t("Say again: {words}", { words: score.weak_words.join(", ") })}</span> : null}
  </span>;
}

/** The one hint card: it grows with the help step (question and words, then a frame, then a model answer). */
export function HintCard({ hint }: { hint: RealtimeHint }) {
  const t = useT();
  const { question, frame, frame_reason, model_sentence, items } = hint;
  return <section className="card agent-hint-card" aria-label={t("Hint")}>
    <strong><T>Hint</T></strong>
    {question ? <p>{question}</p> : null}
    {items.length > 0 ? <p className="small">{items.map(item => item.meaning ? `${item.text} (${item.meaning})` : item.text).join(", ")}</p> : null}
    {frame ? <p>{frame}{frame_reason ? <span className="muted small"> — {frame_reason}</span> : null}</p> : null}
    {model_sentence ? <p className="muted"><T model_sentence={model_sentence}>{"Example: {model_sentence}"}</T></p> : null}
  </section>;
}
