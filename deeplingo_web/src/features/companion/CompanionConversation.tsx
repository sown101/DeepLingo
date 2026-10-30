import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { pcmDurationMs } from "../../lib/audio/wav";
import type { CompanionEntry, CompanionTurn, PracticeSuggestion } from "./companionModels";
import { T, useT, tr } from "../../i18n/i18n";

type Phase = "ready" | "starting" | "idle" | "recording" | "thinking" | "finished" | "failed";

const MAX_UTTERANCE_MS = 15_000;
const MIN_UTTERANCE_MS = 400;

export function companionErrorMessage(error: unknown): string {
  const code = error instanceof ApiError ? error.detail.code : undefined;
  switch (code) {
    case "no_speech_detected":
      return tr("We could not hear you. Check your microphone and try again.");
    case "companion_no_items":
      return tr("Watch and prepare a video first, then come back to talk about it.");
    case "companion_video_not_ready":
      return tr("This video is not ready for conversation yet.");
    case "companion_session_invalid":
      return tr("This conversation has ended. Start a new one.");
    case "language_profile_required":
      return tr("Choose your learning language first.");
    case "speaking_rate_limited":
      return tr("You're talking fast! Wait a few seconds and try again.");
    case "companion_turn_unavailable":
      return tr("The companion could not answer. Please say it again.");
    default:
      if (error instanceof ApiError && (error.kind === "network" || error.kind === "timeout")) {
        return tr("Connection problem. Check your network and retry.");
      }
      return tr("The companion is temporarily unavailable. Please try again.");
  }
}

// Reply audio is a convenience: any playback failure leaves the text conversation working.
function playAudio(turn: CompanionTurn, current: { audio: HTMLAudioElement | null; url: string | null }) {
  if (!turn.audio) return;
  try {
    current.audio?.pause();
    if (current.url) URL.revokeObjectURL(current.url);
    current.audio = null;
    current.url = null;
    const bytes = Uint8Array.from(atob(turn.audio.base64), (char) => char.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: turn.audio.mime_type }));
    const audio = new Audio(url);
    current.audio = audio;
    current.url = url;
    void audio.play().catch(() => {});
  } catch {
    // Unsupported audio APIs or blocked playback: the reply text is still shown.
  }
}

const TOOL_LABEL: Record<PracticeSuggestion["tool"], string> = {
  dictation: "Dictation",
  shadowing: "Shadowing",
};

export interface CompanionConversationProps {
  entry: CompanionEntry;
  item: string | null;
  // Inside the video workspace (M1 S3): starts only when the learner asks, and offers practice
  // suggestions through onPractice instead of leaving the page.
  embedded?: boolean;
  onPractice?: (suggestion: PracticeSuggestion) => void;
  onLeave?: () => void;
}

// One conversation with the companion: practice only, nothing here changes scores or reviews.
export function CompanionConversation({ entry, item, embedded = false, onPractice, onLeave }: CompanionConversationProps) {
  const t = useT();
  const { companion } = useContainer();
  const [phase, setPhase] = useState<Phase>(embedded ? "ready" : "starting");
  const [turns, setTurns] = useState<CompanionTurn[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [hintLevel, setHintLevel] = useState(0);
  const [showSupport, setShowSupport] = useState<Record<number, boolean>>({});
  const [elapsedMs, setElapsedMs] = useState(0);
  const recorderRef = useRef<PcmRecorder | null>(null);
  const timerRef = useRef<number | null>(null);
  const generationRef = useRef(0);
  const playerRef = useRef<{ audio: HTMLAudioElement | null; url: string | null }>({ audio: null, url: null });
  const latest = turns[turns.length - 1];
  // The newest open ticket, read when leaving to let the server close the conversation.
  const openTicketRef = useRef<{ ticket: string; spoke: boolean } | null>(null);
  useEffect(() => {
    openTicketRef.current = latest?.session_ticket
      ? { ticket: latest.session_ticket, spoke: turns.some((turn) => turn.learner_transcript !== null) }
      : null;
  }, [latest, turns]);

  const accept = (turn: CompanionTurn) => {
    setTurns((previous) => [...previous, turn]);
    setHintLevel(0);
    setPhase(turn.finished ? "finished" : "idle");
    playAudio(turn, playerRef.current);
  };

  async function begin() {
    const generation = ++generationRef.current;
    setPhase("starting");
    setError(null);
    setTurns([]);
    try {
      const turn = await companion.start(entry, item);
      if (generation === generationRef.current) accept(turn);
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(companionErrorMessage(cause));
      setPhase("failed");
    }
  }

  useEffect(() => {
    if (!embedded) void begin();
    const player = playerRef.current;
    return () => {
      finishOpenSession();
      generationRef.current += 1;
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
      recorderRef.current?.dispose();
      player.audio?.pause();
      if (player.url) URL.revokeObjectURL(player.url);
    };
    // Start once per mount; the parent keys this component by its entry selection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Best effort: ends the server conversation so a consenting learner's notes are kept.
  function finishOpenSession() {
    const open = openTicketRef.current;
    openTicketRef.current = null;
    if (open?.spoke) void companion.finish(open.ticket).catch(() => {});
  }

  function leave() {
    finishOpenSession();
    if (onLeave) {
      onLeave();
      return;
    }
    generationRef.current += 1;
    recorderRef.current?.dispose();
    recorderRef.current = null;
    playerRef.current.audio?.pause();
    setTurns([]);
    setError(null);
    setPhase("ready");
  }

  async function startRecording() {
    if (phase !== "idle" || recorderRef.current) return;
    setError(null);
    playerRef.current.audio?.pause();
    const generation = generationRef.current;
    try {
      const recorder = await startPcmRecorder();
      if (generation !== generationRef.current) {
        recorder.dispose();
        return;
      }
      recorderRef.current = recorder;
    } catch (cause) {
      setError(cause instanceof MicrophoneError && cause.kind === "denied"
        ? tr("Microphone access was blocked. Allow the microphone in your browser settings and try again.")
        : tr("No microphone is available in this browser."));
      return;
    }
    const startedAt = performance.now();
    setElapsedMs(0);
    setPhase("recording");
    timerRef.current = window.setInterval(() => {
      const elapsed = performance.now() - startedAt;
      setElapsedMs(elapsed);
      if (elapsed >= MAX_UTTERANCE_MS) void stopRecording();
    }, 100);
  }

  async function stopRecording() {
    const recorder = recorderRef.current;
    if (!recorder) return;
    recorderRef.current = null;
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    timerRef.current = null;
    const samples = recorder.stop();
    recorder.dispose();
    const ticket = latest?.session_ticket;
    if (!ticket || pcmDurationMs(samples) < MIN_UTTERANCE_MS) {
      setError(ticket ? tr("That was very short. Hold on a little longer while you speak.") : null);
      setPhase("idle");
      return;
    }
    const generation = generationRef.current;
    setPhase("thinking");
    try {
      const turn = await companion.turn(ticket, samples);
      if (generation === generationRef.current) accept(turn);
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(companionErrorMessage(cause));
      // The same ticket stays valid after a failed turn, so the learner can simply retry.
      setPhase(cause instanceof ApiError && cause.detail.code === "companion_session_invalid" ? "finished" : "idle");
    }
  }

  const Heading = embedded ? "h2" : "h1";
  return (
    <div className={embedded ? "companion-conversation embedded" : "companion-conversation"}>
      <div className="row between">
        <Heading>{embedded ? <T>Companion</T> : <T>Talk with your companion</T>}</Heading>
        {latest ? <span className="muted small"><T turn={latest.turn} max_turns={latest.max_turns}>{"Turn {turn} of {max_turns}"}</T></span> : null}
      </div>
      {latest ? <p className="muted"><T topic={latest.topic}>{"Topic: {topic}"}</T></p> : null}
      <p className="muted small">
        <T>Practice only: nothing here changes your scores or reviews.</T>
        {embedded ? null : (
          <>
            {" · "}
            <Link to={`/companion/realtime?entry=${entry}${item ? `&item=${item}` : ""}`}><T>Reflex practice (trial)</T></Link>
          </>
        )}
      </p>

      {phase === "ready" ? (
        <div className="workspace-card">
          <p className="muted"><T>Talk about your study part: what happens in it and your own experience.</T></p>
          <button type="button" className="btn primary" onClick={() => void begin()}>
            <T>Start talking</T>
          </button>
        </div>
      ) : null}

      <div className="companion-layout">
        <div className="companion-thread">
          <ol className="companion-log" aria-live="polite">
            {turns.map((turn, index) => (
              <li key={index} className="companion-turn">
                {turn.learner_transcript ? (
                  <div className="bubble learner">
                    <span className="sr-only"><T>You said:</T> </span>{turn.learner_transcript}
                  </div>
                ) : null}
                {turn.correction ? (
                  <div className="bubble correction">
                    <span className="strike">{turn.correction.quote}</span> → <strong>{turn.correction.suggestion}</strong>
                    <span className="small">{turn.correction.note}</span>
                  </div>
                ) : null}
                {turn.looked_up.map((word) => (
                  <div key={word.headword} className="bubble lookup" aria-label={`Dictionary: ${word.headword}`}>
                    <strong>{word.headword}</strong>
                    <ul className="small">
                      {word.senses.slice(0, 3).map((sense, i) => (
                        <li key={i}>{sense.part_of_speech ? <em>{sense.part_of_speech} </em> : null}{sense.text}</li>
                      ))}
                    </ul>
                    {word.source_name ? (
                      <span className="small muted">
                        <T>Source:</T>{" "}
                        {word.source_url ? (
                          <a href={word.source_url} target="_blank" rel="noopener noreferrer">{word.source_name}</a>
                        ) : (
                          word.source_name
                        )}
                        {word.source_license ? `, ${word.source_license}` : ""}
                      </span>
                    ) : null}
                  </div>
                ))}
                {turn.used_items.length > 0 ? (
                  <p className="small used-items"><T v1={turn.used_items.map((used) => used.text).join(", ")}>{"Nice! You used: {v1}"}</T></p>
                ) : null}
                <div className="bubble companion">
                  <span lang={turn.language_code}>{turn.reply}</span>
                  {showSupport[index] ? <span className="support small" lang={turn.support_language_code}>{turn.reply_support}</span> : null}
                  <span className="row bubble-actions">
                    {turn.audio ? (
                      <button type="button" className="btn ghost small" onClick={() => playAudio(turn, playerRef.current)}>
                        <T>Play again</T>
                      </button>
                    ) : null}
                    <button type="button" className="btn ghost small"
                      aria-pressed={!!showSupport[index]}
                      onClick={() => setShowSupport((previous) => ({ ...previous, [index]: !previous[index] }))}>
                      <T>Vietnamese</T>
                    </button>
                  </span>
                </div>
                {turn.practice_suggestion && onPractice ? (
                  <div className="bubble suggestion" aria-label={t("Practice suggestion")}>
                    <span className="small" lang={turn.support_language_code}>{turn.practice_suggestion.reason}</span>
                    <button type="button" className="btn secondary small"
                      onClick={() => onPractice(turn.practice_suggestion!)}>
                      <T v1={t(TOOL_LABEL[turn.practice_suggestion.tool])}>{"Open {v1}"}</T>
                    </button>
                  </div>
                ) : null}
              </li>
            ))}
          </ol>

          {phase === "starting" ? <p role="status"><T>Starting the conversation…</T></p> : null}
          {phase === "thinking" ? <p role="status"><T>Listening and thinking…</T></p> : null}
          {error ? <p className="error" role="alert">{error}</p> : null}
        </div>

        {phase !== "ready" ? (
          <aside className="companion-stage" data-phase={phase} aria-label={t("Conversation controls")}>
            <div className="voice-orb" aria-hidden="true">
              <span className="voice-orb-ring" />
              <span className="voice-orb-core">
                <span />
                <span />
                <span />
                <span />
                <span />
              </span>
            </div>
            {latest && !latest.finished && (phase === "idle" || phase === "recording") ? (
              <section className="companion-hints" aria-label={t("Hints")}>
                {hintLevel >= 1 && latest.hints.question ? <p>{latest.hints.question}</p> : null}
                {hintLevel >= 2 && latest.hints.items.length > 0 ? (
                  <ul className="hint-items">
                    {latest.hints.items.map((hint) => (
                      <li key={hint.id}><strong>{hint.text}</strong>{hint.meaning ? ` — ${hint.meaning}` : ""}</li>
                    ))}
                  </ul>
                ) : null}
                {hintLevel >= 3 && latest.hints.frame ? (
                  <p><strong lang={latest.language_code}>{latest.hints.frame.frame}</strong><br />
                    <span className="small muted">{latest.hints.frame.reason}</span></p>
                ) : null}
                {hintLevel >= 4 && latest.hints.model_sentence ? (
                  <p><span lang={latest.language_code}>{latest.hints.model_sentence}</span><br />
                    <span className="small muted"><T>Now say it in your own words.</T></span></p>
                ) : null}
                {hintLevel < 4 ? (
                  <button type="button" className="btn secondary small" onClick={() => setHintLevel((level) => level + 1)}>
                    {hintLevel === 0 ? <T>Need a hint?</T> : <T>Another hint</T>}
                  </button>
                ) : null}
              </section>
            ) : null}

            <div className="row companion-controls">
              {phase === "idle" ? (
                <button type="button" className="btn primary" onClick={() => void startRecording()}>
                  <T>Tap to speak</T>
                </button>
              ) : null}
              {phase === "recording" ? (
                <button type="button" className="btn primary recording" onClick={() => void stopRecording()}>
                  <T v1={Math.ceil((MAX_UTTERANCE_MS - elapsedMs) / 1000)}>{"Tap to send ({v1}s)"}</T>
                </button>
              ) : null}
              {/* M1 Q1: study-plan follow-ups are not offered on web. */}
              {phase === "finished" || phase === "failed" ? (
                <button type="button" className="btn primary" onClick={() => void begin()}>
                  <T>Start a new conversation</T>
                </button>
              ) : null}
              <button type="button" className="btn ghost" onClick={leave}>
                {embedded ? <T>End conversation</T> : <T>Leave</T>}
              </button>
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}
