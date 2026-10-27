import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { createPcmPlayer, type PcmPlayer } from "../../lib/audio/pcmPlayer";
import { FollowUpList } from "../plan/FollowUpList";
import { SessionAnalysis } from "./SessionAnalysis";
import type { AnalysisReference } from "./sessionAnalysisModels";
import { localDay, type PlanItem } from "../plan/planModels";
import type { CompanionEntry } from "./companionModels";
import {
  RealtimeSession,
  realtimeUrl,
  type RealtimeCorrection,
  type RealtimeEvent,
  type RealtimeHint,
  type RealtimeLookup,
} from "./realtimeClient";

type Phase = "idle" | "connecting" | "live" | "ended" | "failed";

interface Line {
  role: "learner" | "companion";
  text: string;
}

type Card =
  | { kind: "hint"; hint: RealtimeHint }
  | { kind: "correction"; correction: RealtimeCorrection }
  | { kind: "lookup"; lookup: RealtimeLookup };

const SEND_INTERVAL_MS = 100;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function realtimeErrorMessage(code: string): string {
  switch (code) {
    case "realtime_not_available":
      return "Reflex practice is not open for this account yet.";
    case "realtime_limit":
      return "You have reached today's reflex practice time. Try the regular conversation.";
    case "realtime_unavailable":
      return "Reflex practice is unavailable right now. Try the regular conversation.";
    case "authentication_required":
      return "Sign in again to start.";
    case "companion_no_items":
      return "Watch and prepare a video first, then come back to practise.";
    case "companion_targets_invalid":
    case "companion_targets_unavailable":
      return "Some selected words are unavailable. Choose your words again.";
    case "companion_video_not_found":
      return "This video is no longer in your Library.";
    case "companion_video_not_ready":
      return "This video is not ready for conversation yet.";
    case "language_profile_required":
      return "Choose your learning language first.";
    default:
      return "Reflex practice could not start. Please try again.";
  }
}

const END_REASON: Record<string, string> = {
  learner_ended: "You ended the conversation.",
  time_limit: "Time is up for this conversation.",
  policy: "The conversation was stopped because a reply broke the practice rules.",
  provider_closed: "The connection to the companion closed.",
  invalid_audio: "The microphone sent audio we could not use.",
};

export function entryFrom(params: URLSearchParams): { entry: CompanionEntry; item: string | null } | null {
  const entry = params.get("entry") ?? "home";
  if (entry === "video") {
    const item = params.get("item") ?? "";
    return UUID_RE.test(item) ? { entry, item } : null;
  }
  return entry === "home" || entry === "review" ? { entry, item: null } : null;
}

// Transcription arrives in pieces; consecutive pieces from the same speaker form one line.
function appendLine(lines: Line[], role: Line["role"], text: string): Line[] {
  const last = lines[lines.length - 1];
  if (last && last.role === role && !last.text.endsWith("\n")) {
    return [...lines.slice(0, -1), { role, text: last.text + text }];
  }
  return [...lines, { role, text: text.trimStart() }];
}

export function RealtimeScreen({ targetConceptIds }: { targetConceptIds?: string[] }) {
  const [params] = useSearchParams();
  const selected = entryFrom(params);
  const { config, gateway } = useContainer();
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [topic, setTopic] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [cards, setCards] = useState<Card[]>([]);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [ended, setEnded] = useState<{ reason: string; remembered: boolean; followUps: PlanItem[]; analysis?: AnalysisReference } | null>(null);
  const session = useRef<RealtimeSession | null>(null);
  const recorder = useRef<PcmRecorder | null>(null);
  const player = useRef<PcmPlayer | null>(null);
  const sampleRate = useRef(24_000);
  const timers = useRef<number[]>([]);
  const deadline = useRef(0);
  const attempt = useRef(0);

  function stopMedia() {
    timers.current.forEach((id) => window.clearInterval(id));
    timers.current = [];
    recorder.current?.dispose();
    recorder.current = null;
    player.current?.close();
    player.current = null;
  }

  useEffect(() => () => {
    attempt.current += 1;
    session.current?.close();
    session.current = null;
    stopMedia();
  }, []);

  function onEvent(event: RealtimeEvent) {
    switch (event.type) {
      case "ready":
        setPhase("live");
        setTopic(event.topic);
        deadline.current = Date.now() + event.max_seconds * 1000;
        setRemaining(event.max_seconds);
        timers.current.push(window.setInterval(() => {
          setRemaining(Math.max(0, Math.round((deadline.current - Date.now()) / 1000)));
        }, 1000));
        timers.current.push(window.setInterval(() => {
          const chunk = recorder.current?.takeChunk();
          if (chunk && chunk.length > 0) session.current?.sendAudio(chunk);
        }, SEND_INTERVAL_MS));
        break;
      case "audio_format":
        sampleRate.current = event.sample_rate;
        break;
      case "transcript":
        setLines((current) => appendLine(current, event.role, event.text));
        break;
      case "turn_complete":
        setLines((current) => current.map((line, index) =>
          index === current.length - 1 && !line.text.endsWith("\n") ? { ...line, text: `${line.text}\n` } : line));
        break;
      case "interrupted":
        player.current?.flush();
        break;
      case "hint":
        setCards((current) => [...current, { kind: "hint", hint: event.hint }]);
        break;
      case "correction":
        setCards((current) => [...current, { kind: "correction", correction: event.correction }]);
        break;
      case "looked_up":
        setCards((current) => [...current, { kind: "lookup", lookup: event.lookup }]);
        break;
      case "ended":
        setEnded({ reason: event.reason, remembered: event.remembered, followUps: event.follow_ups, analysis: event.analysis });
        setPhase("ended");
        stopMedia();
        break;
      case "error":
        setError(realtimeErrorMessage(event.code));
        setPhase("failed");
        stopMedia();
        break;
    }
  }

  async function start() {
    if (!selected) return;
    const currentAttempt = ++attempt.current;
    const isCurrent = () => attempt.current === currentAttempt;
    session.current?.close();
    session.current = null;
    stopMedia();
    setError(null);
    setLines([]);
    setCards([]);
    setEnded(null);
    setPhase("connecting");
    try {
      const auth = await gateway.currentSession();
      if (!isCurrent()) return;
      if (!auth) {
        setError(realtimeErrorMessage("authentication_required"));
        setPhase("failed");
        return;
      }
      // Start the player inside the click so the browser allows playback.
      player.current = createPcmPlayer();
      const capture = await startPcmRecorder();
      // Permission may resolve after leaving the page or choosing different words.
      if (!isCurrent()) {
        capture.dispose();
        return;
      }
      recorder.current = capture;
      const live = new RealtimeSession(realtimeUrl(config.apiBaseUrl), {
        onEvent: (event) => { if (isCurrent()) onEvent(event); },
        onAudio: (samples) => { if (isCurrent()) player.current?.enqueue(samples, sampleRate.current); },
        onClosed: () => {
          if (!isCurrent()) return;
          session.current = null;
          stopMedia();
          setPhase((current) => {
            if (current === "connecting" || current === "live") {
              setError((existing) => existing ?? realtimeErrorMessage("realtime_unavailable"));
              return "failed";
            }
            return current;
          });
        },
      });
      session.current = live;
      live.open(auth.accessToken, { entry: selected.entry, library_item_id: selected.item, day: localDay(),
        ...(targetConceptIds ? { target_concept_ids: targetConceptIds, analyze_session: true } : {}) });
    } catch (cause) {
      if (!isCurrent()) return;
      stopMedia();
      setError(cause instanceof MicrophoneError
        ? cause.kind === "denied"
          ? "Allow microphone access to practise speaking."
          : "No microphone is available in this browser."
        : realtimeErrorMessage("realtime_unavailable"));
      setPhase("failed");
    }
  }

  if (!selected) {
    return (
      <div className="stack">
        <h1>Reflex practice</h1>
        <p className="error" role="alert">This conversation link is not valid.</p>
        <Link to="/home" className="btn secondary">Back home</Link>
      </div>
    );
  }

  const live = phase === "live";
  return (
    <div className="stack">
      <div className="row between">
        <h1>{targetConceptIds ? "Speak with your companion" : "Reflex practice (trial)"}</h1>
        {live && remaining !== null ? (
          <span className="muted small" aria-label="Time left">
            {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}
          </span>
        ) : null}
      </div>
      {topic ? <p className="muted">Topic: {topic}</p> : null}
      <p className="muted small">
        {targetConceptIds ? "After this session, confirmed word use can update your word-use progress. "
          : "Speak freely and the companion answers right away. Practice only: nothing here changes your scores or reviews. "}
        Use headphones so the companion does not hear itself.{" "}
        <Link to={targetConceptIds ? "/words" : "/companion"}>{targetConceptIds ? "My words" : "Regular conversation"}</Link>
      </p>

      {error ? <p className="error" role="alert">{error}</p> : null}

      <div className="row">
        {live ? (
          <>
            <button type="button" className="btn secondary" onClick={() => session.current?.help()}>Hint</button>
            <button type="button" className="btn" onClick={() => { stopMedia(); session.current?.end(); }}>End</button>
          </>
        ) : (
          <button type="button" className="btn" disabled={phase === "connecting"} onClick={() => void start()}>
            {phase === "connecting" ? "Connecting…" : phase === "idle" ? "Start" : "Start again"}
          </button>
        )}
      </div>

      {cards.length > 0 ? (
        <section className="stack" aria-label="Help from the companion">
          {cards.map((card, index) => <HelpCard key={index} card={card} />)}
        </section>
      ) : null}

      {lines.length > 0 ? (
        <section className="stack" aria-label="Transcript" aria-live="polite">
          {lines.map((line, index) => (
            <p key={index} className={line.role === "learner" ? "" : "muted"}>
              <strong>{line.role === "learner" ? "You" : "Companion"}:</strong> {line.text.trim()}
            </p>
          ))}
        </section>
      ) : null}

      {ended ? (
        <section className="stack">
          <p>{END_REASON[ended.reason] ?? "The conversation has ended."}</p>
          {ended.remembered ? <p className="muted small">Your companion noted something to remember.</p> : null}
          <FollowUpList items={ended.followUps} />
          {ended.analysis ? <SessionAnalysis analysis={ended.analysis} /> : null}
          <Link to="/learning-progress">View all learning progress</Link>
          {selected.entry === "video" && params.get("scope") === "video" ?
            <Link className="btn secondary" to={`/library/videos/${selected.item}/learn#word-progress`}
                  state={{ videoId: selected.item, speakingAnalysis: ended.analysis }}>View progress for this video</Link> : null}
        </section>
      ) : null}
    </div>
  );
}

function HelpCard({ card }: { card: Card }) {
  if (card.kind === "correction") {
    const { quote, suggestion, note } = card.correction;
    return (
      <div className="card stack">
        <strong>Try saying it this way</strong>
        <p><s>{quote}</s> → {suggestion}</p>
        <p className="muted small">{note}</p>
      </div>
    );
  }
  if (card.kind === "hint") {
    const { question, frame, frame_reason, model_sentence, items } = card.hint;
    return (
      <div className="card stack">
        <strong>Hint</strong>
        {question ? <p>{question}</p> : null}
        {items.length > 0 ? (
          <p className="small">{items.map((item) => item.meaning ? `${item.text} (${item.meaning})` : item.text)
            .join(", ")}</p>
        ) : null}
        {frame ? <p>{frame}{frame_reason ? <span className="muted small"> — {frame_reason}</span> : null}</p> : null}
        {model_sentence ? <p className="muted">Example: {model_sentence}</p> : null}
      </div>
    );
  }
  const { word, entries } = card.lookup;
  return (
    <div className="card stack">
      <strong>{word}</strong>
      {entries.map((entry, index) => (
        <div key={index} className="small">
          <p>{entry.headword}: {entry.senses.map((sense) => sense.text).join("; ")}</p>
          {entry.source_name ? (
            <p className="muted small">
              Source: {entry.source_url
                ? <a href={entry.source_url} target="_blank" rel="noreferrer noopener">{entry.source_name}</a>
                : entry.source_name}
              {entry.source_license ? ` (${entry.source_license})` : null}
            </p>
          ) : null}
        </div>
      ))}
    </div>
  );
}
