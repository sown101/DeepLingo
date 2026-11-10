import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { useParams } from "react-router-dom";
import type HanziWriterClass from "hanzi-writer";
import { Icon } from "../../design/notebookIcons";
import { T, useT } from "../../i18n/i18n";
import { ScopeState, StudyHeader, StudyMessage, StudySwitch } from "./StudyParts";
import { shortGloss } from "./studySession";
import { useScopeWords, type ScopeWord } from "./useScopeWords";

const GRID_SIZE = 230;
const CANVAS_SCALE = 2;
const NEXT_CHARACTER_MS = 500;
const HAN = /\p{Script=Han}/u;

const hanzi = (word: ScopeWord) => [...word.text].filter((character) => HAN.test(character));
const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function WritingScreen() {
  const { scope = "all" } = useParams();
  const t = useT();
  const loaded = useScopeWords(scope);
  const [showReading, setShowReading] = useState(true);
  const options = <StudySwitch label={t("Show reading")} on={showReading} onToggle={() => setShowReading(!showReading)} />;
  const words = loaded.words.filter((word) => word.languageCode.startsWith("zh") && hanzi(word).length > 0);
  return (
    <div className="st-page">
      <StudyHeader scope={scope} title={t("Writing practice")} options={options} />
      {loaded.isLoading || loaded.isError ? <ScopeState {...loaded} />
        : words.length === 0 ? <StudyMessage><p><T>Writing practice is for Chinese words. This notebook has none yet.</T></p></StudyMessage>
          : <WritingDesk words={words} showReading={showReading} />}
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

  const live = useRef({ free, template, charIndex, count: characters.length });
  live.current = { free, template, charIndex, count: characters.length };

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
      onComplete: () => {
        const { charIndex: current, count } = live.current;
        if (current + 1 < count) {
          nextTimer.current = window.setTimeout(() => setCharIndex(current + 1), NEXT_CHARACTER_MS);
        } else setFinished(true);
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
