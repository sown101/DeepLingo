import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { Mascot } from "../../design/Mascot";
import { T, useT } from "../../i18n/i18n";
import { ExercisePrompt, ExerciseView } from "./Exercises";
import { REVIEW_MODES, newEventId, newPassId, type Answer, type AnswerResult, type ReviewMode } from "./reviewModels";
import "./review.css";

const KIND_LABELS: Record<string, string> = {
  flashcard: "Flashcard", choice: "Choose the meaning", listening: "Listening", cloze: "Fill in the blank",
  pronunciation: "Pronunciation", writing: "Writing",
};

interface Attempt { eventId: string; answer: Answer | null; wav: Blob | null; hintUsed: boolean }

/**
 * The one review session for every exercise type (TARGET_DESIGN 5). The server gives the pass's cards with their
 * exercises; each answer goes back to the server, which grades it, moves the card's schedule at most once in this pass
 * and logs it. A lost response is sent again with the same event id and is stored once.
 */
export function ReviewSessionScreen() {
  const t = useT();
  const { language = "" } = useParams();
  const [params] = useSearchParams();
  const { review } = useContainer();
  const rawMode = params.get("mode") ?? "mixed";
  const mode: ReviewMode = (REVIEW_MODES as readonly string[]).includes(rawMode) ? rawMode as ReviewMode : "mixed";
  const conceptIds = useMemo(() => (params.get("concepts") ?? "").split(",").filter(Boolean).slice(0, 50), [params]);
  const back = params.get("back") ?? "/words/lists";
  const [passId, setPassId] = useState(newPassId);
  const due = useQuery({
    queryKey: ["review-due", language, mode, conceptIds.join(","), passId],
    queryFn: () => review.due(language, mode, conceptIds),
    staleTime: Infinity, refetchOnWindowFocus: false, retry: false,
  });
  const [index, setIndex] = useState(0);
  const [results, setResults] = useState<AnswerResult[]>([]);
  const [current, setCurrent] = useState<AnswerResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const attempt = useRef<Attempt | null>(null);
  const shownAt = useRef(performance.now());
  const audio = useRef<HTMLAudioElement | null>(null);
  const cards = due.data?.cards ?? [];
  const card = cards[index];

  useEffect(() => { shownAt.current = performance.now(); attempt.current = null; }, [index, passId]);
  useEffect(() => () => audio.current?.pause(), []);

  async function send(next: Attempt) {
    if (!card) return;
    attempt.current = next;
    setBusy(true);
    setFailed(null);
    try {
      const result = next.wav
        ? await review.answerPronunciation({ clientEventId: next.eventId, passId, conceptId: card.conceptId, languageCode: language }, next.wav)
        : await review.answer({
          clientEventId: next.eventId, passId, conceptId: card.conceptId, languageCode: language,
          exerciseType: card.exercise.type as Exclude<typeof card.exercise.type, "pronunciation">,
          answer: next.answer as Answer, hintUsed: next.hintUsed, responseMs: Math.round(performance.now() - shownAt.current),
        });
      setCurrent(result);
      setResults((list) => [...list, result]);
    } catch {
      setFailed(t("The answer was not received. Send it again."));
    } finally {
      setBusy(false);
    }
  }

  async function play() {
    if (!card) return;
    try {
      const url = await review.audioUrl(card.conceptId);
      audio.current?.pause();
      audio.current = new Audio(url);
      await audio.current.play();
    } catch {
      setFailed(t("Audio is not available for this word."));
    }
  }

  function next() {
    setCurrent(null);
    setFailed(null);
    setIndex((value) => value + 1);
  }

  function again() {
    setResults([]);
    setCurrent(null);
    setIndex(0);
    setPassId(newPassId());
  }

  const header = <div className="rv-head">
    <h1><T>Review</T> · <span lang={language}>{language.toUpperCase()}</span></h1>
    <Link className="dl-btn dl-btn--plain dl-btn--sm" to={back}><T>Leave review</T></Link>
  </div>;

  if (due.isLoading) return <section className="rv-screen">{header}<p role="status"><T>Loading your cards…</T></p></section>;
  if (due.isError || !due.data) {
    return <section className="rv-screen">{header}<div className="rv-card" role="alert">
      <p className="error"><T>Your cards could not be loaded.</T></p>
      <button type="button" className="dl-btn dl-btn--secondary" onClick={() => void due.refetch()}><T>Retry</T></button>
    </div></section>;
  }
  if (cards.length === 0) {
    return <section className="rv-screen">{header}<div className="rv-card rv-summary">
      <Mascot state="sleepy" />
      <p><T>Nothing to review in this deck right now.</T></p>
      <Link className="dl-btn dl-btn--primary" to={back}><T>Back to the notebook</T></Link>
    </div></section>;
  }
  if (!card) {
    const right = results.filter((result) => result.correct).length;
    return <section className="rv-screen">{header}<div className="rv-card rv-summary" role="status">
      <Mascot state="happy" />
      <h2><T>Review complete</T></h2>
      <p>{t("{right} of {total} right", { right, total: results.length })}</p>
      <div className="rv-row">
        <button type="button" className="dl-btn dl-btn--primary" onClick={again}><T>Review again</T></button>
        <Link className="dl-btn dl-btn--secondary" to={back}><T>Back to the notebook</T></Link>
      </div>
    </div></section>;
  }

  const kind = card.exercise.type;
  return <section className="rv-screen" aria-label={t("Review session")}>
    {header}
    <div className="rv-progress" role="progressbar" aria-label={t("Progress")} aria-valuemin={0} aria-valuemax={cards.length} aria-valuenow={index}>
      <i style={{ width: `${(index / cards.length) * 100}%` }} />
    </div>
    <p className="rv-muted">{t("Card {n} of {total}", { n: index + 1, total: cards.length })} · {t(KIND_LABELS[kind])}</p>
    <article className="rv-card" key={`${passId}:${index}`} data-exercise={kind}>
      <ExercisePrompt card={card} languageCode={language} onPlay={() => void play()} />
      <ExerciseView card={card} languageCode={language} result={current} busy={busy} onPlay={() => void play()}
        onAnswer={(answer, hintUsed = false) => void send({ eventId: newEventId(), answer, wav: null, hintUsed })}
        onSpeak={(wav) => void send({ eventId: newEventId(), answer: null, wav, hintUsed: false })} />
      {failed ? <div className="rv-row" role="alert">
        <p className="error">{failed}</p>
        {attempt.current ? <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={busy}
          onClick={() => attempt.current && void send(attempt.current)}><T>Send again</T></button> : null}
      </div> : null}
      {current ? <div className="rv-feedback" data-correct={String(current.correct)} role="status">
        <strong>{current.correct ? <T>Correct</T> : <T>Not quite</T>}</strong>
        {kind !== "flashcard" ? <p>{t("Answer: {answer}", { answer: current.expected })}</p> : null}
        <button type="button" className="dl-btn dl-btn--primary" autoFocus onClick={next}><T>Next</T></button>
      </div> : null}
    </article>
  </section>;
}
