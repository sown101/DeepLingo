import { useEffect, useRef, useState, type FormEvent } from "react";
import { T, useT } from "../../i18n/i18n";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { encodeWav, pcmDurationMs } from "../../lib/audio/wav";
import { useContainer } from "../../app/container";
import type { SelfUsage } from "../words/notebookApi";
import { HanziPad } from "./HanziPad";
import type { Answer, AnswerResult, ReviewCard } from "./reviewModels";

export interface ExerciseProps {
  card: ReviewCard;
  languageCode: string;
  result: AnswerResult | null;
  busy: boolean;
  onAnswer: (answer: Answer, hintUsed?: boolean) => void;
  onSpeak: (wav: Blob) => void;
  onPlay: () => void;
}

const RATINGS = [
  { rating: "again", label: "Again" }, { rating: "hard", label: "Hard" },
  { rating: "good", label: "Good" }, { rating: "easy", label: "Easy" },
] as const;
// "Can use" is the learner's own view of using the word (PRD 8.9); it is saved on the word and never moves the schedule.
const USAGE: { value: SelfUsage; label: string }[] = [
  { value: "not_yet", label: "Not yet" }, { value: "with_help", label: "With a hint" }, { value: "on_my_own", label: "On my own" },
];
const MAX_RECORDING_MS = 8_000;
const MIN_RECORDING_MS = 300;

/** One card's exercise, whichever type the server built. The answer is graded on the server. */
export function ExerciseView(props: ExerciseProps) {
  const exercise = props.card.exercise;
  switch (exercise.type) {
    case "flashcard": return <FlashcardExercise {...props} />;
    case "choice": return <ChoiceExercise {...props} options={exercise.options} />;
    case "listening": return <ChoiceExercise {...props} options={exercise.options} listening />;
    case "cloze": return <TypedExercise {...props} />;
    case "writing": return exercise.script === "strokes"
      ? <HanziPad characters={exercise.characters} disabled={props.busy || !!props.result}
          onDone={(done) => props.onAnswer({ text: done.text, mistakes: done.mistakes }, done.hintUsed)} />
      : <TypedExercise {...props} />;
    case "pronunciation": return <PronunciationExercise {...props} />;
  }
}

/** What the card shows above the answer area. */
export function ExercisePrompt({ card, languageCode, onPlay }: Pick<ExerciseProps, "card" | "languageCode" | "onPlay">) {
  const t = useT();
  const exercise = card.exercise;
  const listen = <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={onPlay}><T>Listen</T></button>;
  switch (exercise.type) {
    case "flashcard":
    case "pronunciation":
      return <>
        <p className="rv-word" lang={languageCode}>{exercise.text}</p>
        {exercise.reading ? <p className="rv-reading">{exercise.reading}</p> : null}
        {exercise.type === "pronunciation" && exercise.meaning ? <p className="rv-muted">{exercise.meaning}</p> : null}
        <div className="rv-row">{listen}</div>
      </>;
    case "choice":
      return <>
        <p className="rv-kind"><T>Choose the meaning</T></p>
        <p className="rv-word" lang={languageCode}>{exercise.text}</p>
        {exercise.reading ? <p className="rv-reading">{exercise.reading}</p> : null}
        {exercise.sentence ? <p className="rv-sentence" lang={languageCode}>{exercise.sentence}</p> : null}
      </>;
    case "listening":
      return <><p className="rv-kind"><T>Listen and choose the word</T></p><div className="rv-row">{listen}</div></>;
    case "cloze":
      return <>
        <p className="rv-kind"><T>Fill in the blank</T></p>
        <p className="rv-sentence" lang={languageCode}>{exercise.sentence}</p>
        {exercise.meaning ? <p className="rv-muted">{t("Meaning: {meaning}", { meaning: exercise.meaning })}</p> : null}
      </>;
    case "writing":
      return exercise.script === "strokes" ? <>
        <p className="rv-kind"><T>Write the characters</T></p>
        {exercise.reading ? <p className="rv-reading">{exercise.reading}</p> : null}
        {exercise.meaning ? <p className="rv-meaning">{exercise.meaning}</p> : null}
        <div className="rv-row">{listen}</div>
      </> : <>
        <p className="rv-kind"><T>Listen and write the word</T></p>
        <p className="rv-meaning">{exercise.meaning}</p>
        <div className="rv-row">{listen}</div>
      </>;
  }
}

function FlashcardExercise({ card, languageCode, result, busy, onAnswer }: ExerciseProps) {
  const t = useT();
  const [shown, setShown] = useState(false);
  const exercise = card.exercise.type === "flashcard" ? card.exercise : null;
  if (!exercise) return null;
  if (!shown && !result) {
    return <button type="button" className="dl-btn dl-btn--primary dl-btn--block" onClick={() => setShown(true)}><T>Show the answer</T></button>;
  }
  return <>
    {exercise.meaning ? <p className="rv-meaning">{exercise.meaning}</p> : null}
    {exercise.sentence ? <p className="rv-sentence" lang={languageCode}>{exercise.sentence.text}</p> : null}
    <div className="rv-ratings" role="group" aria-label={t("How well did you remember?")}>
      {RATINGS.map((item) => <button key={item.rating} type="button" className="dl-btn dl-btn--secondary"
        aria-pressed={result?.grade === item.rating} disabled={busy || !!result}
        onClick={() => onAnswer({ rating: item.rating })}>{t(item.label)}</button>)}
    </div>
    <CanUse conceptId={card.conceptId} />
  </>;
}

function CanUse({ conceptId }: { conceptId: string }) {
  const t = useT();
  const { notebook } = useContainer();
  const [saved, setSaved] = useState<SelfUsage | null>(null);
  const [failed, setFailed] = useState(false);
  async function save(value: SelfUsage) {
    setFailed(false);
    try {
      await notebook.setPersonal(conceptId, { self_usage: value });
      setSaved(value);
    } catch {
      setFailed(true);
    }
  }
  return <div className="stack">
    <p className="rv-kind"><T>Can use</T></p>
    <div className="rv-row" role="group" aria-label={t("Can use")}>
      {USAGE.map((item) => <button key={item.value} type="button" className="dl-btn dl-btn--plain dl-btn--sm" aria-pressed={saved === item.value}
        onClick={() => void save(item.value)}>{t(item.label)}</button>)}
    </div>
    {failed ? <p className="error" role="alert"><T>That could not be saved. Please try again.</T></p> : null}
  </div>;
}

function ChoiceExercise({ result, busy, onAnswer, options, listening = false, languageCode }: ExerciseProps & { options: string[]; listening?: boolean }) {
  const [picked, setPicked] = useState<string | null>(null);
  const resultFor = (option: string) => {
    if (!result) return undefined;
    if (option === result.expected) return "correct";
    return option === picked ? "incorrect" : undefined;
  };
  return <div className="rv-options">
    {options.map((option) => <button key={option} type="button" className="rv-option" lang={listening ? languageCode : undefined}
      data-result={resultFor(option)} disabled={busy || !!result}
      onClick={() => { setPicked(option); onAnswer({ option }); }}>{option}</button>)}
    <button type="button" className="dl-btn dl-btn--plain" disabled={busy || !!result} onClick={() => { setPicked(null); onAnswer({ dont_know: true }); }}>
      <T>I don't know</T>
    </button>
  </div>;
}

function TypedExercise({ card, result, busy, onAnswer, languageCode }: ExerciseProps) {
  const t = useT();
  const [text, setText] = useState("");
  const [hint, setHint] = useState(false);
  const [ignoreAccents, setIgnoreAccents] = useState(false);
  const writing = card.exercise.type === "writing";
  const latin = !/^(zh|ja)\b/i.test(languageCode);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    onAnswer(writing ? { text: text.trim(), ignore_accents: ignoreAccents } : { text: text.trim() }, hint);
  }
  return <form className="stack" onSubmit={submit}>
    <div className="rv-row">
      <input className="rv-input" lang={languageCode} autoComplete="off" autoCapitalize="off" spellCheck={false}
        aria-label={t("Your answer")} value={text} disabled={busy || !!result} onChange={(event) => setText(event.target.value)} />
      <button type="submit" className="dl-btn dl-btn--primary" disabled={busy || !!result || !text.trim()}><T>Check</T></button>
    </div>
    <div className="rv-row">
      <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" disabled={hint || !!result} onClick={() => setHint(true)}><T>Hint</T></button>
      {hint ? <span className="rv-muted">{t("Starts with “{letter}”", { letter: [...card.text][0] ?? "" })}</span> : null}
      {writing && latin ? <label className="rv-check"><input type="checkbox" checked={ignoreAccents} onChange={(event) => setIgnoreAccents(event.target.checked)} /><T>Ignore accents</T></label> : null}
    </div>
  </form>;
}

function PronunciationExercise({ result, busy, onSpeak }: ExerciseProps) {
  const t = useT();
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<PcmRecorder | null>(null);
  const timer = useRef<number | null>(null);

  useEffect(() => () => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    recorder.current?.dispose();
  }, []);

  function stop() {
    const active = recorder.current;
    if (!active) return;
    recorder.current = null;
    if (timer.current !== null) window.clearTimeout(timer.current);
    setRecording(false);
    const samples = active.stop();
    if (pcmDurationMs(samples) < MIN_RECORDING_MS) { setError(t("That was too short. Say the whole word, then press Stop.")); return; }
    onSpeak(encodeWav(samples));
  }

  async function start() {
    setError(null);
    try {
      recorder.current = await startPcmRecorder();
    } catch (cause) {
      setError(cause instanceof MicrophoneError && cause.kind === "denied"
        ? t("Microphone access was blocked. Allow the microphone in your browser settings and try again.")
        : t("No microphone is available in this browser."));
      return;
    }
    setRecording(true);
    timer.current = window.setTimeout(stop, MAX_RECORDING_MS);
  }

  return <div className="stack">
    <button type="button" className="dl-btn dl-btn--primary" disabled={busy || !!result}
      onClick={() => void (recording ? stop() : start())}>{recording ? <T>Stop recording</T> : <T>Start recording</T>}</button>
    {busy ? <p className="rv-muted" role="status"><T>Checking your pronunciation…</T></p> : null}
    {error ? <p className="error" role="alert">{error}</p> : null}
  </div>;
}
