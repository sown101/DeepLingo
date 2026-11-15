import { useCallback, useEffect, useRef, useState, type FormEvent, type PointerEvent } from "react";
import { useParams } from "react-router-dom";
import type HanziWriterClass from "hanzi-writer";
import { useContainer } from "../../app/container";
import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { ScopeState, StudyHeader, StudyMessage, StudySwitch } from "./StudyParts";
import { newEventId, type Answer, type AnswerResult } from "../review/reviewModels";
import { useWordAudio } from "../words/useWordAudio";
import { shortGloss } from "./studySession";
import { useScopeWords, type ScopeWord } from "./useScopeWords";

const GRID_SIZE = 230;
const CANVAS_SCALE = 2;
const NEXT_CHARACTER_MS = 500;
const HAN = /\p{Script=Han}/u;

const hanzi = (word: ScopeWord) => [...word.text].filter((character) => HAN.test(character));
const STROKE_LANGUAGE = /^(zh|ja)\b/;
const isHanWord = (word: ScopeWord) => STROKE_LANGUAGE.test(word.languageCode) && hanzi(word).length > 0
  && hanzi(word).length === [...word.text.replace(/\s/g, "")].length;

/** A finished word is sent to the server, which grades and logs it. Writing is practice: it never moves the schedule. */
function useWritingResult() {
  const { review } = useContainer();
  const [failed, setFailed] = useState(false);
  const send = useCallback(async (word: ScopeWord, answer: Answer, hintUsed: boolean): Promise<AnswerResult | null> => {
    setFailed(false);
    try {
      return await review.answer({ clientEventId: newEventId(), passId: null, conceptId: word.conceptId, languageCode: word.languageCode,
        exerciseType: "writing", answer, hintUsed, responseMs: null });
    } catch {
      setFailed(true);
      return null;
    }
  }, [review]);
  return { send, failed };
}
const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function WritingScreen() {
  const { scope = "all" } = useParams();
  const t = useT();
  const loaded = useScopeWords(scope);
  const [showReading, setShowReading] = useState(true);
  const options = <StudySwitch label={t("Show reading")} on={showReading} onToggle={() => setShowReading(!showReading)} />;
  // Han characters are written stroke by stroke; any other script is written from memory after hearing the word.
  const strokeWords = loaded.words.filter(isHanWord);
  const letterWords = loaded.words.filter((word) => !STROKE_LANGUAGE.test(word.languageCode));
  return (
    <div className="st-page">
      <StudyHeader scope={scope} title={t("Writing practice")} options={options} />
      {loaded.isLoading || loaded.isError ? <ScopeState {...loaded} />
        : strokeWords.length ? <WritingDesk words={strokeWords} showReading={showReading} />
          : letterWords.length ? <LetterDesk words={letterWords} />
            : <StudyMessage><p><T>This notebook has no words yet.</T></p></StudyMessage>}
    </div>
  );
}

function WritingDesk({ words, showReading }: { words: ScopeWord[]; showReading: boolean }) {
  const t = useT();
  const [wordIndex, setWordIndex] = useState(0);
  const [charIndex, setCharIndex] = useState(0);
  const [finished, setFinished] = useState(false);
  const [free, setFree] = useState(false);
  const [template, setTemplate] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [hinting, setHinting] = useState(false);
  const [query, setQuery] = useState("");

  const host = useRef<HTMLDivElement>(null);
  const writer = useRef<HanziWriterClass | null>(null);
  const canvas = useRef<FreeCanvasHandle | null>(null);
  const nextTimer = useRef<number | null>(null);

  const word = words[Math.min(wordIndex, words.length - 1)];
  const characters = hanzi(word);
  const character = characters[Math.min(charIndex, characters.length - 1)];

  const result = useWritingResult();
  const mistakes = useRef(0);
  const hinted = useRef(false);
  const live = useRef({ free, template, charIndex, count: characters.length, word, send: result.send });
  live.current = { free, template, charIndex, count: characters.length, word, send: result.send };

  const clearNextTimer = () => {
    if (nextTimer.current !== null) window.clearTimeout(nextTimer.current);
    nextTimer.current = null;
  };

  const startQuiz = useCallback(() => {
    const active = writer.current;
    if (!active) return;
    active.cancelQuiz();
    void active.hideCharacter();
    if (live.current.free) { void active.hideOutline(); return; }
    void (live.current.template ? active.showOutline() : active.hideOutline());
    void Promise.resolve(active.quiz({
      onComplete: (summary?: { totalMistakes?: number }) => {
        const { charIndex: current, count, word: written, send } = live.current;
        mistakes.current += summary?.totalMistakes ?? 0;
        if (current + 1 < count) {
          nextTimer.current = window.setTimeout(() => setCharIndex(current + 1), NEXT_CHARACTER_MS);
        } else {
          setFinished(true);
          void send(written, { text: hanzi(written).join(""), mistakes: mistakes.current }, hinted.current);
        }
      },
    })).catch(() => setLoadFailed(true));
  }, []);

  // The library is loaded here, not at start-up, and fetches each character's strokes from its CDN.
  useEffect(() => {
    const target = host.current;
    if (!target) return;
    let current = true;
    let created: HanziWriterClass | null = null;
    setLoadFailed(false);
    setHinting(false);
    clearNextTimer();
    target.innerHTML = "";
    void import("hanzi-writer").then(({ default: HanziWriter }) => {
      if (!current) return;
      created = HanziWriter.create(target, character, {
        width: GRID_SIZE, height: GRID_SIZE, padding: 12, showCharacter: false, showOutline: false,
        strokeColor: token("--label"), outlineColor: token("--separator"), drawingColor: token("--blue-strong"),
        highlightColor: token("--blue-strong"), drawingWidth: 12,
        onLoadCharDataError: () => {
          // The library throws on any call once loading failed, so nothing may reach it until a retry.
          if (current) { writer.current = null; setLoadFailed(true); }
        },
      });
      writer.current = created;
      startQuiz();
    }).catch(() => { if (current) setLoadFailed(true); });
    return () => {
      current = false;
      clearNextTimer();
      writer.current = null;
      try { created?.cancelQuiz(); } catch { /* the character never loaded */ }
      target.innerHTML = "";
    };
  }, [character, charIndex, loadAttempt, wordIndex, startQuiz]);

  useEffect(() => { startQuiz(); clearNextTimer(); setHinting(false); }, [free, startQuiz]);

  useEffect(() => {
    if (free || !writer.current) return;
    void (template ? writer.current.showOutline() : writer.current.hideOutline());
  }, [template, free]);

  function pickWord(index: number) {
    setWordIndex(index);
    setCharIndex(0);
    setFinished(false);
    mistakes.current = 0;
    hinted.current = false;
  }
  const nextWord = () => pickWord((wordIndex + 1) % words.length);

  function pickCharacter(index: number) {
    if (index === charIndex && !finished) return;
    setCharIndex(index);
    setFinished(false);
    if (index === charIndex) startQuiz();
  }

  function erase() {
    canvas.current?.clear();
    if (free) return;
    clearNextTimer();
    setFinished(false);
    setHinting(false);
    startQuiz();
  }

  function showStrokes() {
    const active = writer.current;
    if (!active || hinting) return;
    setHinting(true);
    hinted.current = true;
    active.cancelQuiz();
    void active.animateCharacter({
      onComplete: () => {
        setHinting(false);
        if (writer.current !== active) return;
        if (live.current.free) void active.hideCharacter(); else startQuiz();
      },
    });
  }

  const needle = query.trim().toLowerCase();
  const visible = words.map((item, index) => ({ item, index }))
    .filter(({ item }) => `${item.text} ${item.reading ?? ""} ${item.gloss ?? ""}`.toLowerCase().includes(needle));

  return (
    <div className="st-wr">
      <section className="st-wr-main">
        <div className="st-wr-free"><StudySwitch label={t("Free writing")} on={free} onToggle={() => setFree(!free)} /></div>
        {showReading && word.reading ? <div className="st-wr-word">{word.reading}</div> : null}
        {characters.length > 1 ? (
          <div className="st-wr-steps" role="group" aria-label={t("Characters in this word")}>
            {characters.map((item, index) => (
              <button key={`${item}-${index}`} type="button" lang="zh" aria-current={index === charIndex ? "step" : undefined}
                className={`${index === charIndex ? "on" : ""}${finished || index < charIndex ? " done" : ""}`} onClick={() => pickCharacter(index)}>{item}</button>
            ))}
          </div>
        ) : null}
        <div className="st-wr-grid">
          <svg className="st-wr-lines" viewBox="0 0 100 100" aria-hidden="true">
            <path d="M50 0V100M0 50H100M0 0L100 100M100 0L0 100" />
          </svg>
          <div ref={host} className={`st-wr-writer${free ? " behind" : ""}`} aria-label={t("Writing area")} role="group" />
          {free ? <FreeCanvas key={`${wordIndex}:${charIndex}`} label={t("Writing area")} handle={canvas} /> : null}
        </div>
        {shortGloss(word) ? <div className="st-reading">{shortGloss(word)}</div> : null}
        {loadFailed ? (
          <div className="st-wr-failed" role="alert">
            <span><T>This character could not be loaded. Check your connection and try again.</T></span>
            <button type="button" className="nb-link" onClick={() => setLoadAttempt(loadAttempt + 1)}><T>Retry</T></button>
          </div>
        ) : null}
        {finished && !free ? <p className="st-done" role="status"><T>Well done. Every stroke is in place.</T></p> : null}
        {result.failed ? <p className="st-note" role="status"><T>Your result could not be saved.</T></p> : null}
        <div className="st-wr-tools">
          <button type="button" aria-label={t("Show stroke order")} disabled={loadFailed || hinting} onClick={showStrokes}><Icon name="hint" /></button>
          <button type="button" aria-label={t("Erase")} onClick={erase}><Icon name="erase" /></button>
          <button type="button" aria-label={t("Show template")} aria-pressed={template} disabled={free} onClick={() => setTemplate(!template)}><Icon name="eye" /></button>
        </div>
        <button type="button" className="nb-btn main st-wr-next" onClick={nextWord}><T>Next word</T></button>
      </section>
      <aside className="st-wr-side">
        <label className="nb-search"><Icon name="search" /><input value={query} placeholder={t("Search")} aria-label={t("Find a word")} onChange={(event) => setQuery(event.target.value)} /></label>
        <div className="st-wr-list">
          {visible.map(({ item, index }) => (
            <button key={item.conceptId} type="button" className={index === wordIndex ? "on" : ""} aria-current={index === wordIndex ? "true" : undefined} onClick={() => pickWord(index)}>
              <small>{item.reading}</small><span lang="zh">{item.text}</span>
            </button>
          ))}
        </div>
      </aside>
    </div>
  );
}

interface FreeCanvasHandle { clear: () => void }

// Free writing has nothing to check: the learner draws on a blank square.
function FreeCanvas({ label, handle }: { label: string; handle: React.MutableRefObject<FreeCanvasHandle | null> }) {
  const node = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);

  useEffect(() => {
    const context = node.current?.getContext?.("2d");
    if (!context || !node.current) return;
    context.lineCap = "round";
    context.lineJoin = "round";
    context.lineWidth = 14;
    context.strokeStyle = token("--label");
    const size = node.current.width;
    handle.current = { clear: () => context.clearRect(0, 0, size, size) };
    return () => { handle.current = null; };
  }, [handle]);

  const point = (event: PointerEvent<HTMLCanvasElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    return [(event.clientX - box.left) * CANVAS_SCALE, (event.clientY - box.top) * CANVAS_SCALE] as const;
  };
  return (
    <canvas ref={node} className="st-wr-canvas" width={GRID_SIZE * CANVAS_SCALE} height={GRID_SIZE * CANVAS_SCALE} aria-label={label} role="img"
      onPointerDown={(event) => {
        drawing.current = true;
        event.currentTarget.setPointerCapture?.(event.pointerId);
        const context = event.currentTarget.getContext("2d");
        context?.beginPath();
        context?.moveTo(...point(event));
      }}
      onPointerMove={(event) => {
        if (!drawing.current) return;
        const context = event.currentTarget.getContext("2d");
        context?.lineTo(...point(event));
        context?.stroke();
      }}
      onPointerUp={() => { drawing.current = false; }} onPointerCancel={() => { drawing.current = false; }} />
  );
}

// Writing in a script without strokes: hear the word, see its meaning, write it; the server checks the spelling.
function LetterDesk({ words }: { words: ScopeWord[] }) {
  const t = useT();
  const audio = useWordAudio();
  const result = useWritingResult();
  const [wordIndex, setWordIndex] = useState(0);
  const [typed, setTyped] = useState("");
  const [ignoreAccents, setIgnoreAccents] = useState(false);
  const [graded, setGraded] = useState<AnswerResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const word = words[Math.min(wordIndex, words.length - 1)];

  function pickWord(index: number) {
    setWordIndex(index);
    setTyped("");
    setGraded(null);
  }
  async function check(event: FormEvent) {
    event.preventDefault();
    if (graded) { pickWord((wordIndex + 1) % words.length); return; }
    if (!typed.trim() || busy) return;
    setBusy(true);
    setGraded(await result.send(word, { text: typed.trim(), ignore_accents: ignoreAccents }, false));
    setBusy(false);
  }
  const say = () => void audio.play(word.languageCode, word.text, 1, word.conceptId);
  const needle = query.trim().toLowerCase();
  const visible = words.map((item, index) => ({ item, index }))
    .filter(({ item }) => `${item.text} ${item.gloss ?? ""}`.toLowerCase().includes(needle));

  return (
    <div className="st-wr">
      <form className="st-wr-main" onSubmit={(event) => void check(event)}>
        <div className="st-q-head">
          <div className="st-reading">{shortGloss(word) || word.gloss}</div>
          <button type="button" className="nb-round" aria-label={t("Listen")} onClick={say}><Icon name="sound" /></button>
        </div>
        <input className="nb-input" autoFocus value={typed} disabled={!!graded || busy} placeholder={t("Type the word")} aria-label={t("Type the word")}
          lang={word.languageCode} autoComplete="off" autoCapitalize="off" spellCheck={false} onChange={(event) => setTyped(event.target.value)} />
        <StudySwitch label={t("Ignore accents")} on={ignoreAccents} onToggle={() => setIgnoreAccents(!ignoreAccents)} />
        {graded ? <div className={`st-fb ${graded.correct ? "good" : "bad"}`} role="status">
          <span>{graded.correct ? <T>Correct</T> : <T answer={graded.expected}>{"Not quite · Answer: {answer}"}</T>}</span>
        </div> : null}
        {result.failed ? <p className="st-note" role="status"><T>Your result could not be saved.</T></p> : null}
        {audio.failed ? <p className="st-note" role="status"><T>Audio is not available for this word.</T></p> : null}
        <button className="nb-btn main st-wr-next" disabled={busy || (!graded && !typed.trim())}>{graded ? <T>Next word</T> : <T>Check</T>}</button>
      </form>
      <aside className="st-wr-side">
        <label className="nb-search"><Icon name="search" /><input value={query} placeholder={t("Search")} aria-label={t("Find a word")} onChange={(event) => setQuery(event.target.value)} /></label>
        <div className="st-wr-list">
          {visible.map(({ item, index }) => (
            <button key={item.conceptId} type="button" className={index === wordIndex ? "on" : ""} aria-current={index === wordIndex ? "true" : undefined} onClick={() => pickWord(index)}>
              <small>{shortGloss(item)}</small><span lang={item.languageCode}>{item.text}</span>
            </button>
          ))}
        </div>
      </aside>
    </div>
  );
}
