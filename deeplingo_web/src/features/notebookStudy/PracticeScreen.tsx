import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { Icon } from "../../design/notebookIcons";
import { Mascot } from "../../design/Mascot";
import { T, useT } from "../../i18n/i18n";
import { useWordAudio } from "../words/useWordAudio";
import type { ExampleSentence } from "../words/wordsModels";
import { MatchQuestion, OrderQuestion, SpeakQuestion, WriteQuestion } from "./practiceQuestions";
import { ReviewSetupSheet } from "./ReviewSetupSheet";
import { ScopeState, SpeedSlider, StudyHeader, StudyMessage, StudySwitch } from "./StudyParts";
import { buildQuestions, isPracticeState, joinParts, MAX_QUESTIONS, scopeHref, shortGloss, shuffled, type PracticeRouteState, type Question, type StudyDisplay } from "./studySession";
import type { StudyWord } from "./studyTypes";
import { useScopeWords } from "./useScopeWords";

const MAX_IMAGES = 24;

export function PracticeScreen() {
  const { scope = "all" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const t = useT();
  const loaded = useScopeWords(scope);
  const [round, setRound] = useState(0);
  const session = isPracticeState(location.state) ? location.state : null;
  const ready = !loaded.isLoading && !loaded.isError;

  if (!ready) return <div className="st-page"><StudyHeader scope={scope} title={t("Review")} /><ScopeState {...loaded} /></div>;
  // Opened without choosing anything (a shared link, a new tab): ask first.
  if (!session) return <div className="st-page"><StudyHeader scope={scope} title={t("Review")} /><ReviewSetupSheet scope={scope} words={loaded.words} onClose={() => navigate(scopeHref(scope))} /></div>;
  return <PracticeRun key={round} scope={scope} session={session} scopeWords={loaded.words} onAgain={() => setRound(round + 1)} />;
}

interface Outcome { word: StudyWord; right: boolean; skipped: boolean }

// Extra practice is graded here in the browser. It never calls a rating, schedule or review endpoint.
function PracticeRun({ scope, session, scopeWords, onAgain }: { scope: string; session: PracticeRouteState; scopeWords: StudyWord[]; onAgain: () => void }) {
  const t = useT();
  const { words: wordsApi, notebook } = useContainer();
  const audio = useWordAudio();
  const [display, setDisplay] = useState<StudyDisplay>(session.display);
  const [speed, setSpeed] = useState(1);
  const [questions, setQuestions] = useState<Question[] | null>(null);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState<boolean | null>(null);
  const [checked, setChecked] = useState(false);
  const [outcomes, setOutcomes] = useState<Outcome[]>([]);

  const wordsAtStart = useRef(scopeWords);
  useEffect(() => {
    let live = true;
    const scopeList = wordsAtStart.current;
    const wanted = new Set(session.conceptIds);
    const pool = shuffled(scopeList.filter((word) => wanted.has(word.conceptId))).slice(0, MAX_QUESTIONS);
    async function load() {
      const examples = new Map<string, ExampleSentence[]>();
      if (session.types.includes("order")) {
        // read_only: this screen never asks the server to write or seed an example.
        await Promise.all(pool.map(async (word) => {
          examples.set(word.conceptId, await wordsApi.examples(word.conceptId, true).catch(() => []));
        }));
      }
      if (live) setQuestions(buildQuestions(pool, scopeList, session.types, examples));
    }
    void load();
    return () => { live = false; };
  }, [session, wordsApi]);

  const imageIds = [...new Set((questions ?? []).filter((q) => q.kind === "write" || q.kind === "speak").map((q) => q.word.conceptId))].slice(0, MAX_IMAGES);
  const images = useQuery({
    queryKey: ["notebook-study-images", imageIds],
    queryFn: () => notebook.images(imageIds),
    enabled: display.images && imageIds.length > 0,
    retry: false,
  }).data;

  const options = <>
    <StudySwitch label={t("Show the answer right away")} on={display.showAnswer} onToggle={() => setDisplay({ ...display, showAnswer: !display.showAnswer })} />
    <StudySwitch label={t("Images")} on={display.images} onToggle={() => setDisplay({ ...display, images: !display.images })} />
    <StudySwitch label={t("Show reading")} on={display.reading} onToggle={() => setDisplay({ ...display, reading: !display.reading })} />
    <div className="nb-sep" />
    <SpeedSlider speed={speed} onChange={setSpeed} />
  </>;
  const shell = (body: React.ReactNode) => <div className="st-page"><StudyHeader scope={scope} title={t("Review")} options={options} />{body}</div>;

  if (questions === null) return shell(<StudyMessage><p role="status"><T>Getting your questions ready…</T></p></StudyMessage>);
  if (questions.length === 0) {
    return shell(<StudyMessage>
      <p><T>These words have nothing to practise this way yet. An example sentence or a meaning is missing.</T></p>
      <Link className="nb-btn main" to={scopeHref(scope)}><T>Back to notebook</T></Link>
    </StudyMessage>);
  }

  const question = questions[index];
  if (!question) {
    const graded = outcomes.filter((item) => !item.skipped);
    const good = graded.filter((item) => item.right).length;
    const missed = [...new Map(graded.filter((item) => !item.right).map((item) => [item.word.conceptId, item.word])).values()];
    return shell(<StudyMessage>
      <Mascot state="happy" className="st-summary-mascot" />
      <b className="st-summary-score">{good}/{graded.length}</b>
      <p><T>You finished this practice.</T></p>
      <p className="st-note"><T>Extra practice does not change your review schedule or word levels.</T></p>
      {missed.length ? <div className="st-missed">
        <span className="st-note"><T>Worth another look</T></span>
        <div className="nb-chips st-wrap">{missed.map((word) => <span key={word.conceptId} className="nb-chip st-static" lang={word.languageCode}>{word.text}</span>)}</div>
      </div> : null}
      <div className="st-summary-actions">
        <Link className="nb-btn" to={scopeHref(scope)}><T>Back to notebook</T></Link>
        <button type="button" className="nb-btn" onClick={onAgain}><T>Practise again</T></button>
        {session.reviewHref ? <Link className="nb-btn main" to={session.reviewHref}><T>Continue to scheduled review</T></Link> : null}
      </div>
    </StudyMessage>);
  }

  const lang = question.word.languageCode;
  const say = () => void audio.play(lang, question.word.text, speed);
  const image = images?.find((item) => item.conceptId === question.word.conceptId);
  const imageSlot = display.images && image ? (
    <figure className="st-q-image">
      <img src={image.thumbnailUrl ?? image.imageUrl} alt="" />
      {image.creator || image.license ? <figcaption>{[image.creator, image.license].filter(Boolean).join(" · ")}</figcaption> : null}
    </figure>
  ) : null;

  function finish(skipped = false) {
    setOutcomes([...outcomes, { word: question.word, right: !skipped && answer === true, skipped }]);
    setAnswer(null);
    setChecked(false);
    setIndex(index + 1);
  }
  function primary(event?: FormEvent) {
    event?.preventDefault();
    if (checked) finish();
    else if (question.kind === "speak") finish(true);
    else if (answer !== null) setChecked(true);
  }

  const canCheck = checked || question.kind === "speak" || answer !== null;
  const answerText = question.kind === "order" ? joinParts(question.parts, lang)
    : question.kind === "write" ? `${question.word.text} — ${shortGloss(question.word)}` : null;
  const buttonLabel = checked ? "Continue" : question.kind === "speak" ? "Skip" : "Check";
  const progress = `${Math.round((index / questions.length) * 100)}%`;

  return shell(
    <form className="st-card" onSubmit={primary}>
      <div className="st-progress">
        <span><i style={{ width: progress }} /></span>
        <span>{index + 1}/{questions.length}</span>
      </div>
      {question.kind === "match" ? <MatchQuestion key={question.id} question={question} locked={checked} onAnswer={setAnswer} />
        : question.kind === "order" ? <OrderQuestion key={question.id} question={question} locked={checked} onAnswer={setAnswer} />
          : question.kind === "write" ? <WriteQuestion key={question.id} question={question} locked={checked} onAnswer={setAnswer} imageSlot={imageSlot} />
            : <SpeakQuestion key={question.id} question={question} reading={display.reading} imageSlot={imageSlot} onListen={say}
                onScored={(right) => { setAnswer((before) => before === true || right); setChecked(true); }} />}
      {checked && question.kind !== "speak" ? (
        <div className={`st-fb ${answer ? "good" : "bad"}`}>
          <span>{answer ? <T>Correct</T> : display.showAnswer && answerText ? <T answer={answerText}>{"Not quite · Answer: {answer}"}</T> : <T>Not quite</T>}</span>
          <button type="button" aria-label={t("Listen")} onClick={say}><Icon name="sound" /></button>
        </div>
      ) : null}
      {audio.failed ? <p className="st-note" role="status"><T>Audio is not available for this word.</T></p> : null}
      <button className={`nb-btn wide${checked || answer !== null ? " main" : ""}`} disabled={!canCheck}>{t(buttonLabel)}</button>
    </form>,
  );
}
