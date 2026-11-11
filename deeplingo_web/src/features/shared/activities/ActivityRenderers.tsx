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
import { T, useT } from "../../../i18n/i18n";

export interface ActivityRendererProps {
  activity: ParsedActivity;
  busy: boolean;
  onSubmit: (answer: ActivityAnswer) => void;
  feedback?: { correct: boolean } | null;
}

// All renderers submit ONLY learner responses. Expected answers never appear
// in these components; the backend owns grading.
export function McqRenderer({ activity, busy, onSubmit, feedback }: ActivityRendererProps) {
  const t = useT();
  const [selected, setSelected] = useState<number | null>(null);
  if (activity.payload.kind !== "mcq") return null;
  const { question, options } = activity.payload.execution;
  return (
    <div className="stack">
      <h2 className="activity-question">{question}</h2>
      <div className="stack tight" role="radiogroup" aria-label={t("Answer options")}>
        {options.map((option, index) => (
          <button
            key={index}
            type="button"
            role="radio"
            aria-checked={selected === index}
            className={selected === index ? "option selected" : "option"}
            disabled={busy || !!feedback}
            data-result={feedback && selected === index ? feedback.correct ? "correct" : "incorrect" : undefined}
            onClick={() => setSelected(index)}
          >
            {feedback && selected === index ? <span aria-hidden="true">{feedback.correct ? "✓" : "×"}</span> : null}{option}
          </button>
        ))}
      </div>
      {!feedback ? <button
        type="button"
        className="dl-btn dl-btn--primary"
        disabled={busy || selected === null}
        onClick={() => selected !== null && onSubmit({ selected_option: selected })}
      >
        {busy ? <T>Submitting…</T> : <T>Check</T>}
      </button> : null}
    </div>
  );
}

export function ClozeRenderer({ activity, busy, onSubmit, feedback }: ActivityRendererProps) {
  const t = useT();
  const [text, setText] = useState("");
  if (activity.payload.kind !== "cloze") return null;
  const { cloze_text } = activity.payload.execution;
  return (
    <div className="stack">
      <h2><T>Complete the sentence</T></h2>
      <p className="cloze-text" aria-label={t("Sentence with a blank")}>
        {renderCloze(cloze_text)}
      </p>
      <label htmlFor="cloze-answer"><T>Your answer for the blank</T></label>
      <input
        id="cloze-answer"
        type="text"
        autoComplete="off"
        value={text}
        disabled={busy || !!feedback}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !busy && !feedback && !e.nativeEvent.isComposing && text.trim()) onSubmit({ text: text.trim() });
        }}
      />
      {!feedback ? <button
        type="button"
        className="dl-btn dl-btn--primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? <T>Submitting…</T> : <T>Check</T>}
      </button> : null}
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
  const t = useT();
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
          title={t("Dictation audio")}
          src={src}
          // `autoplay` lets the learner's click on Play start this cross-origin player;
          // without it the browser waited for a click inside the video itself.
          allow="autoplay; encrypted-media; picture-in-picture"
          onLoad={() => postPlayerListening(iframeRef.current)}
        />
        <div className="row">
          <button type="button" className="dl-btn dl-btn--secondary" onClick={play} disabled={playing}>
            {playing ? <T>Playing…</T> : played ? <T>Play again</T> : <T>Play</T>}
          </button>
        </div>
      </div>
      <label htmlFor="dictation-answer"><T>Type what you hear</T></label>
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
        className="dl-btn dl-btn--primary"
        disabled={busy || !text.trim()}
        onClick={() => onSubmit({ text: text.trim() })}
      >
        {busy ? <T>Submitting…</T> : <T>Check</T>}
      </button>
    </div>
  );
}

export function UnknownActivityRenderer({ activity }: { activity: ParsedActivity }) {
  return (
    <div className="stack">
      <h2><T>Activity unavailable</T></h2>
      <p className="muted">
        <T>This activity type is not supported on Web yet. You can continue to the next item.</T>
      </p>
      <p className="small muted"><T activityType={activity.activityType}>{"Type: {activityType}"}</T></p>
    </div>
  );
}
