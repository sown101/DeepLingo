import { useEffect, useState } from "react";
import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { AttemptControls } from "./AttemptControls";
import { ExampleSource } from "./StudyParts";
import { shortGloss, typedMatches, type OrderChip, type Question } from "./studySession";
import { usePronunciationAttempt } from "./usePronunciationAttempt";

type Of<Kind extends Question["kind"]> = Extract<Question, { kind: Kind }>;

interface AnswerProps { locked: boolean; onAnswer: (right: boolean | null) => void }

export function MatchQuestion({ question, locked, onAnswer }: AnswerProps & { question: Of<"match"> }) {
  const t = useT();
  const [picked, setPicked] = useState<string | null>(null);
  const [done, setDone] = useState<string[]>([]);
  const [misses, setMisses] = useState(0);
  const [wrong, setWrong] = useState(false);

  function choose(id: string) {
    if (locked || !picked) return;
    if (picked === id) {
      const next = [...done, id];
      setDone(next);
      setPicked(null);
      setWrong(false);
      if (next.length === question.left.length) onAnswer(misses === 0);
    } else {
      setMisses(misses + 1);
      setPicked(null);
      setWrong(true);
    }
  }
  const tone = (id: string) => (done.includes(id) ? " good" : "");
  return <>
    <div className="st-q-title"><T>Match each word with its meaning</T></div>
    <div className="st-ans-grid">
      <div className="st-ans-col" role="group" aria-label={t("Words")}>
        {question.left.map((word) => (
          <button key={word.conceptId} type="button" lang={word.languageCode} disabled={locked || done.includes(word.conceptId)} aria-pressed={picked === word.conceptId}
            className={`st-ans${tone(word.conceptId)}${picked === word.conceptId ? " on" : ""}`} onClick={() => { setPicked(word.conceptId); setWrong(false); }}>{word.text}</button>
        ))}
      </div>
      <div className="st-ans-col" role="group" aria-label={t("Meanings")}>
        {question.right.map((word) => (
          <button key={word.conceptId} type="button" disabled={locked || done.includes(word.conceptId)}
            className={`st-ans${tone(word.conceptId)}`} onClick={() => choose(word.conceptId)}>{shortGloss(word)}</button>
        ))}
      </div>
    </div>
    {wrong ? <p className="st-note" role="status"><T>Those two do not match. Try again.</T></p> : null}
  </>;
}

export function OrderQuestion({ question, locked, onAnswer }: AnswerProps & { question: Of<"order"> }) {
  const [placed, setPlaced] = useState<OrderChip[]>([]);
  const [bank, setBank] = useState(question.bank);

  function update(nextPlaced: OrderChip[], nextBank: OrderChip[]) {
    setPlaced(nextPlaced);
    setBank(nextBank);
    onAnswer(nextBank.length === 0 ? nextPlaced.every((chip, i) => chip.text === question.parts[i]) : null);
  }
  const lang = question.word.languageCode;
  return <>
    <div className="st-q-title"><T>Put the sentence in order</T></div>
    {question.example.translation ? <div className="st-reading">{question.example.translation}</div> : null}
    <div className="st-dropzone" data-testid="order-placed">
      {placed.map((chip) => (
        <button key={chip.key} type="button" className="nb-chip" lang={lang} disabled={locked} onClick={() => update(placed.filter((item) => item !== chip), [...bank, chip])}>{chip.text}</button>
      ))}
    </div>
    <div className="nb-chips st-wrap" data-testid="order-bank">
      {bank.map((chip) => (
        <button key={chip.key} type="button" className="nb-chip" lang={lang} disabled={locked} onClick={() => update([...placed, chip], bank.filter((item) => item !== chip))}>{chip.text}</button>
      ))}
    </div>
    <ExampleSource example={question.example} />
  </>;
}

export function WriteQuestion({ question, locked, onAnswer, imageSlot }: AnswerProps & { question: Of<"write">; imageSlot: React.ReactNode }) {
  const t = useT();
  const [typed, setTyped] = useState("");
  return <>
    <div className="st-q-title"><T>Write the word with this meaning</T></div>
    {imageSlot}
    <div>{shortGloss(question.word)}</div>
    <input className="nb-input" autoFocus value={typed} disabled={locked} placeholder={t("Type the word")} aria-label={t("Type the word")} lang={question.word.languageCode}
      onChange={(event) => { setTyped(event.target.value); onAnswer(event.target.value.trim() ? typedMatches(event.target.value, question.word) : null); }} />
  </>;
}

export function SpeakQuestion({ question, reading, onScored, onListen, imageSlot }: {
  question: Of<"speak">; reading: boolean; onScored: (right: boolean) => void; onListen: () => void; imageSlot: React.ReactNode;
}) {
  const t = useT();
  const attempt = usePronunciationAttempt();
  const { result } = attempt;
  useEffect(() => {
    if (result) onScored(result.band !== "retry");
    // A new score is the only event here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result]);
  const { word } = question;
  return <>
    <div className="st-q-title"><T>Say this word out loud</T></div>
    {imageSlot}
    <div className="st-q-head">
      <div className="st-q-word" lang={word.languageCode}>{word.text}</div>
      <button type="button" className="nb-round" aria-label={t("Listen")} onClick={onListen}><Icon name="sound" /></button>
    </div>
    {reading && word.reading ? <div className="st-reading">{word.reading}</div> : null}
    <AttemptControls attempt={attempt} word={word} />
  </>;
}
