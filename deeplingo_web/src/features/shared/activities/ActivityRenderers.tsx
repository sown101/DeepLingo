import { useState, useEffect, useRef, useCallback } from "react";
import type { ActivityAnswer, ParsedActivity } from "./activityModels";
import {
  playerIsPlaying,
  playerPositionMs,
  postPlayerCommand,
  postPlayerListening,
  readPlayerMessage,
  youTubeEmbedSrc,
} from "../../../lib/media";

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
  const [played, setPlayed] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const readyRef = useRef(false);
  const pendingPlayRef = useRef(false);
  const confirmTimerRef = useRef<number | null>(null);
  const isDictation = activity.payload.kind === "dictation";
  const startMs = activity.payload.kind === "dictation" ? activity.payload.execution.audio.start_ms : 0;
  const endMs = activity.payload.kind === "dictation" ? activity.payload.execution.audio.end_ms : 0;

  const startClip = useCallback(() => {
    postPlayerCommand(iframeRef.current, { func: "seekTo", args: [startMs / 1000, true] });
    postPlayerCommand(iframeRef.current, { func: "playVideo" });
  }, [startMs]);

  // Player state and the clip end come from the trusted embed; playback stops at the clip
  // end so the learner hears only the sentence. A Play pressed before the player is ready
  // waits for `onReady`. Hooks precede the early return so their order is stable for every
  // activity kind.
  useEffect(() => {
    if (!isDictation) return;
    function onMessage(event: MessageEvent) {
      const message = readPlayerMessage(event, iframeRef.current?.contentWindow ?? null);
      if (!message) return;
      if (message.event === "onReady" || message.event === "initialDelivery") {
        readyRef.current = true;
        if (pendingPlayRef.current) {
          pendingPlayRef.current = false;
          startClip();
        }
      }
      const state = playerIsPlaying(message);
      if (state !== null) setPlaying(state);
      if (state === true && confirmTimerRef.current !== null) {
        window.clearTimeout(confirmTimerRef.current);
        confirmTimerRef.current = null;
      }
      const position = playerPositionMs(message);
      if (position !== null && position >= endMs) {
        postPlayerCommand(iframeRef.current, { func: "pauseVideo" });
        setPlaying(false);
      }
    }
    window.addEventListener("message", onMessage);
    const frame = iframeRef.current;
    return () => {
      window.removeEventListener("message", onMessage);
      if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
      postPlayerCommand(frame, { func: "pauseVideo" });
    };
  }, [isDictation, endMs, startClip]);

  if (activity.payload.kind !== "dictation") return null;
  const { audio, prompt } = activity.payload.execution;

  // Learner-triggered playback only: the iframe loads with autoplay disabled
  // so browser autoplay policy is respected.
  const src = `${youTubeEmbedSrc(audio.external_video_id, window.location.origin)}&start=${Math.floor(audio.start_ms / 1000)}`;

  function play() {
    if (readyRef.current) startClip();
    else pendingPlayRef.current = true;
    setPlaying(true);
    setPlayed(true);
    // If the embed never reports playing (still loading or blocked), re-enable the button.
    if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
    confirmTimerRef.current = window.setTimeout(() => {
      confirmTimerRef.current = null;
      setPlaying(false);
    }, 4000);
  }

  return (
    <div className="stack">
      <h2>{prompt}</h2>
      <div className="dictation-audio">
        <iframe
          ref={iframeRef}
          title="Dictation audio"
          src={src}
          // `autoplay` lets the learner's click on Play start this cross-origin player;
          // without it the browser waited for a click inside the video itself.
          allow="autoplay; encrypted-media; picture-in-picture"
          onLoad={() => postPlayerListening(iframeRef.current)}
        />
        <div className="row">
          <button type="button" className="btn secondary" onClick={play} disabled={playing}>
            {playing ? "Playing…" : played ? "Play again" : "Play"}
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
