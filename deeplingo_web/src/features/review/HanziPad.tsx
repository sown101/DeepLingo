import { useEffect, useRef, useState } from "react";
import type HanziWriterClass from "hanzi-writer";
import { T, useT } from "../../i18n/i18n";

const GRID_SIZE = 240;
const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || undefined;

/**
 * Writing Han characters stroke by stroke over a faint outline (hanzi-writer quiz). Each character is a quiz; when the
 * last one is written the pad reports the characters and the strokes the learner got wrong. "Show strokes" animates the
 * character and counts as a hint. When the stroke data cannot be loaded, the learner types the characters instead.
 */
export function HanziPad({ characters, disabled, onDone }: {
  characters: string;
  disabled: boolean;
  onDone: (result: { text: string; mistakes: number; hintUsed: boolean }) => void;
}) {
  const t = useT();
  const chars = [...characters];
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState(false);
  const [typed, setTyped] = useState("");
  const host = useRef<HTMLDivElement>(null);
  const writer = useRef<HanziWriterClass | null>(null);
  const mistakes = useRef(0);
  const hinted = useRef(false);
  const character = chars[Math.min(index, chars.length - 1)];

  useEffect(() => {
    const target = host.current;
    if (!target || disabled || failed) return;
    let live = true;
    let created: HanziWriterClass | null = null;
    target.innerHTML = "";
    void import("hanzi-writer").then(({ default: HanziWriter }) => {
      if (!live) return;
      created = HanziWriter.create(target, character, {
        width: GRID_SIZE, height: GRID_SIZE, padding: 12, showCharacter: false, showOutline: true,
        strokeColor: token("--label"), outlineColor: token("--separator"), drawingColor: token("--blue-strong"),
        highlightColor: token("--blue-strong"), drawingWidth: 12,
        onLoadCharDataError: () => { if (live) { writer.current = null; setFailed(true); } },
      });
      writer.current = created;
      void Promise.resolve(created.quiz({
        onComplete: (summary: { totalMistakes: number }) => {
          mistakes.current += summary.totalMistakes;
          if (index + 1 < chars.length) setIndex(index + 1);
          else onDone({ text: characters, mistakes: mistakes.current, hintUsed: hinted.current });
        },
      })).catch(() => { if (live) setFailed(true); });
    }).catch(() => { if (live) setFailed(true); });
    return () => {
      live = false;
      writer.current = null;
      try { created?.cancelQuiz(); } catch { /* the character never loaded */ }
      target.innerHTML = "";
    };
    // `chars` and `onDone` follow `characters` and the parent's answer handler; the quiz restarts per character.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [character, index, disabled, failed]);

  function showStrokes() {
    hinted.current = true;
    void writer.current?.animateCharacter({ onComplete: () => { void writer.current?.quiz(); } });
  }

  if (failed) {
    return <form className="rv-row" onSubmit={(event) => {
      event.preventDefault();
      if (typed.trim()) onDone({ text: typed.trim(), mistakes: 0, hintUsed: hinted.current });
    }}>
      <p className="rv-muted" role="status"><T>Stroke order could not be loaded. Type the characters instead.</T></p>
      <input className="rv-input" lang="zh" aria-label={t("Your answer")} value={typed} disabled={disabled} onChange={(event) => setTyped(event.target.value)} />
      <button type="submit" className="dl-btn dl-btn--primary" disabled={disabled || !typed.trim()}><T>Check</T></button>
    </form>;
  }
  return <div className="stack">
    <div className="rv-chars" aria-label={t("Character {n} of {total}", { n: index + 1, total: chars.length })}>
      {chars.map((item, position) => <span key={`${item}-${position}`} aria-current={position === index ? "true" : undefined}>{position < index ? item : "?"}</span>)}
    </div>
    <div ref={host} className="rv-pad" data-testid="hanzi-pad" aria-label={t("Writing pad")} />
    <div className="rv-row">
      <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={disabled} onClick={showStrokes}><T>Show strokes</T></button>
    </div>
  </div>;
}
