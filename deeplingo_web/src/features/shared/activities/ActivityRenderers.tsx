import { useState, useEffect, useRef } from "react";
import type { ActivityAnswer, ParsedActivity } from "./activityModels";

export interface ActivityRendererProps {
  activity: ParsedActivity;
  busy: boolean;
  onSubmit: (answer: ActivityAnswer) => void;
}

// All renderers submit ONLY learner responses. Expected answers never appear
// in these components; the backend owns grading.
export function McqRenderer({ activity, busy, onSubmit }: ActivityRendererProps) {
  const [selected, setSelected] = useState<number | null>(null);
  if (activity.payload.kind !== "mcq") return null;
  const { question, options } = activity.payload.execution;
  return (
    <div className="stack">
      <h2 className="activity-question">{question}</h2>
      <div className="stack tight" role="radiogroup" aria-label="Answer options">
        {options.map((option, index) => (
          <button
            key={index}
            type="button"
            role="radio"
            aria-checked={selected === index}
            className={selected === index ? "option selected" : "option"}
            disabled={busy}
            onClick={() => setSelected(index)}
          >
            {option}
          </button>
        ))}
      </div>
      <button
        type="button"
        className="btn primary"
        disabled={busy || selected === null}
        onClick={() => selected !== null && onSubmit({ selected_option: selected })}
      >
        {busy ? "Submitting…" : "Check"}
      </button>
    </div>
  );
}

export function ClozeRenderer({ activity, busy, onSubmit }: ActivityRendererProps) {
  const [text, setText] = useState("");
  if (activity.payload.kind !== "cloze") return null;
  const { cloze_text } = activity.payload.execution;
  return (
    <div className="stack">
      <h2>Complete the sentence</h2>
      <p className="cloze-text" aria-label="Sentence with a blank">
        {renderCloze(cloze_text)}
      </p>
      <label htmlFor="cloze-answer">Your answer for the blank</label>
      <input
        id="cloze-answer"
        type="text"
        autoComplete="off"
        value={text}
        disabled={busy}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && text.trim()) onSubmit({ text: text.trim() });
        }}
      />
      <button
        type="button"
        className="btn primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? "Submitting…" : "Check"}
      </button>
    </div>
  );
}

// The backend uses a six-underscore marker ("______") for the blank.
function renderCloze(clozeText: string): React.ReactNode {
  const MARKER = "______";
  const parts = clozeText.split(MARKER);
  if (parts.length === 1) return clozeText;
  return parts.map((part, index) => (
    <span key={index}>
      {part}
      {index < parts.length - 1 ? <span className="cloze-blank">_____</span> : null}
    </span>
  ));
}

export function DictationRenderer({ activity, busy, onSubmit }: ActivityRendererProps) {
  const [text, setText] = useState("");
  const [playing, setPlaying] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const replayRef = useRef(0);
  const isDictation = activity.payload.kind === "dictation";

  // Pause on unmount. Declared before the early return so hook order stays
  // stable regardless of the rendered activity payload kind. The frame is
  // captured at effect time so the cleanup pauses the mounted iframe.
  useEffect(() => {
    if (!isDictation) return;
    const frame = iframeRef.current;
    return () => {
      try {
        frame?.contentWindow?.postMessage(
          JSON.stringify({ event: "command", func: "pauseVideo", args: [] }),
          "*",
        );
      } catch {
        // ignore
      }
    };
  }, [isDictation]);

  if (activity.payload.kind !== "dictation") return null;
  const { audio, prompt } = activity.payload.execution;

  // Learner-triggered playback only: the iframe loads with autoplay disabled
  // so browser autoplay policy is respected.
  const src = `https://www.youtube-nocookie.com/embed/${audio.external_video_id}?enablejsapi=1&origin=${window.location.origin}&playsinline=1&start=${Math.floor(audio.start_ms / 1000)}`;

  function command(func: string, args: unknown[] = []) {
    try {
      iframeRef.current?.contentWindow?.postMessage(
        JSON.stringify({ event: "command", func, args }),
        "*",
      );
    } catch {
      // ignore
    }
  }

  function play() {
    command("seekTo", [audio.start_ms / 1000, true]);
    command("playVideo");
    setPlaying(true);
  }

  function replay() {
    replayRef.current += 1;
    command("seekTo", [audio.start_ms / 1000, true]);
    command("playVideo");
    setPlaying(true);
  }

  return (
    <div className="stack">
      <h2>{prompt}</h2>
      <div className="dictation-audio">
        <iframe ref={iframeRef} title="Dictation audio" src={src} allow="encrypted-media; picture-in-picture" />
        <div className="row">
          <button type="button" className="btn secondary" onClick={play} disabled={playing}>
            {playing ? "Playing…" : "Play"}
          </button>
          <button type="button" className="btn ghost" onClick={replay} disabled={!playing && replayRef.current === 0}>
            Replay
          </button>
        </div>
      </div>
      <label htmlFor="dictation-answer">Type what you hear</label>
      <textarea
        id="dictation-answer"
        rows={3}
        autoComplete="off"
        value={text}
        disabled={busy}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="button"
        className="btn primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? "Submitting…" : "Check"}
      </button>
    </div>
  );
}

export function TranslationRenderer({ activity, busy, onSubmit }: ActivityRendererProps) {
  const [text, setText] = useState("");
  if (activity.payload.kind !== "translation") return null;
  const { instruction, source_text } = activity.payload.execution;
  return (
    <div className="stack">
      <h2>{instruction}</h2>
      <p className="cloze-text">{source_text}</p>
      <label htmlFor="translation-answer">Your translation</label>
      <textarea
        id="translation-answer"
        rows={3}
        value={text}
        disabled={busy}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="button"
        className="btn primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? "Submitting…" : "Check"}
      </button>
    </div>
  );
}

export function SentenceBuildRenderer({ activity, busy, onSubmit }: ActivityRendererProps) {
  const [text, setText] = useState("");
  if (activity.payload.kind !== "sentence_build") return null;
  const { instruction, meaning_hint } = activity.payload.execution;
  return (
    <div className="stack">
      <h2>{instruction}</h2>
      <p className="muted">Hint: {meaning_hint}</p>
      <label htmlFor="sentence-answer">Your sentence</label>
      <textarea
        id="sentence-answer"
        rows={2}
        value={text}
        disabled={busy}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="button"
        className="btn primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? "Submitting…" : "Check"}
      </button>
    </div>
  );
}

export function UnknownActivityRenderer({ activity }: { activity: ParsedActivity }) {
  return (
    <div className="stack">
      <h2>Activity unavailable</h2>
      <p className="muted">
        This activity type is not supported on Web yet. You can continue to the next item.
      </p>
      <p className="small muted">Type: {activity.activityType}</p>
    </div>
  );
}
