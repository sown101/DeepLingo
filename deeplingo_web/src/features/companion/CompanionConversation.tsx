import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { pcmDurationMs } from "../../lib/audio/wav";
import type { CompanionEntry, CompanionTurn, PracticeSuggestion } from "./companionModels";
import { FollowUpList } from "../plan/FollowUpList";

type Phase = "ready" | "starting" | "idle" | "recording" | "thinking" | "finished" | "failed";

const MAX_UTTERANCE_MS = 15_000;
const MIN_UTTERANCE_MS = 400;

export function companionErrorMessage(error: unknown): string {
  const code = error instanceof ApiError ? error.detail.code : undefined;
  switch (code) {
    case "no_speech_detected":
      return "We could not hear you. Check your microphone and try again.";
    case "companion_no_items":
      return "Watch and prepare a video first, then come back to talk about it.";
    case "companion_video_not_ready":
      return "This video is not ready for conversation yet.";
    case "companion_session_invalid":
      return "This conversation has ended. Start a new one.";
    case "language_profile_required":
      return "Choose your learning language first.";
    case "speaking_rate_limited":
      return "You're talking fast! Wait a few seconds and try again.";
    case "companion_turn_unavailable":
      return "The companion could not answer. Please say it again.";
    default:
      if (error instanceof ApiError && (error.kind === "network" || error.kind === "timeout")) {
        return "Connection problem. Check your network and retry.";
      }
      return "The companion is temporarily unavailable. Please try again.";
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
  const { companion } = useContainer();
  const [phase, setPhase] = useState<Phase>(embedded ? "ready" : "starting");
  const [consent, setConsent] = useState<"hidden" | "saving" | "decided">("hidden");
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
  // The newest open ticket, read when leaving to let the server keep memory notes.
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
    setConsent("hidden");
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

  async function decideMemory(enabled: boolean) {
    setConsent("saving");
    try {
      await companion.setMemoryEnabled(enabled);
      setConsent("decided");
    } catch {
      setConsent("hidden");
      setError("We could not save your choice. Please try again.");
    }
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
        ? "Microphone access was blocked. Allow the microphone in your browser settings and try again."
        : "No microphone is available in this browser.");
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
      setError(ticket ? "That was very short. Hold on a little longer while you speak." : null);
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
        <Heading>{embedded ? "Companion" : "Talk with your companion"}</Heading>
        {latest ? <span className="muted small">Turn {latest.turn} of {latest.max_turns}</span> : null}
      </div>
      {latest ? <p className="muted">Topic: {latest.topic}</p> : null}
      <p className="muted small">
        Practice only: nothing here changes your scores or reviews.{" "}
        <Link to="/companion/memory">What your companion remembers</Link>
        {embedded ? null : (
          <>
            {" · "}
            <Link to={`/companion/realtime?entry=${entry}${item ? `&item=${item}` : ""}`}>Reflex practice (trial)</Link>
          </>
        )}
      </p>

      {phase === "ready" ? (
        <div className="workspace-card">
          <p className="muted">Talk about your study part: what happens in it and your own experience.</p>
          <button type="button" className="btn primary" onClick={() => void begin()}>
            Start talking
          </button>
        </div>
      ) : null}

      <div className="companion-layout">
        <div className="companion-thread">
          {turns[0]?.memory_status === "ask" && consent !== "decided" ? (
            <section className="card companion-consent" aria-label="Companion memory">
              <h2>Cho phép bạn đồng hành ghi nhớ?</h2>
              <p className="small">
                Bạn đồng hành có thể ghi lại vài ghi chú ngắn sau mỗi cuộc trò chuyện: chủ đề bạn thích, lỗi
                bạn hay gặp, từ bạn đã dùng và cách bạn muốn được giúp. Không lưu ghi âm hay toàn bộ cuộc trò
                chuyện. Ghi chú tự xoá sau 180 ngày; bạn xem, xoá hoặc tắt bất cứ lúc nào.{" "}
                <Link to="/privacy">Chính sách quyền riêng tư</Link>
              </p>
              <div className="row">
                <button type="button" className="btn primary small" disabled={consent === "saving"}
                  onClick={() => void decideMemory(true)}>
                  Cho phép
                </button>
                <button type="button" className="btn ghost small" disabled={consent === "saving"}
                  onClick={() => void decideMemory(false)}>
                  Không, cảm ơn
                </button>
              </div>
            </section>
          ) : null}

          {turns[0] && turns[0].memory_used.length > 0 ? (
            <details className="card companion-remembers">
              <summary>
                Bạn đồng hành đang nhớ {turns[0].memory_used.length} điều về bạn
              </summary>
              <ul className="small">
                {turns[0].memory_used.map((note) => <li key={note.id}>{note.text}</li>)}
              </ul>
              <Link to="/companion/memory" className="small">Xem hoặc sửa ghi nhớ</Link>
            </details>
          ) : null}

          <ol className="companion-log" aria-live="polite">
            {turns.map((turn, index) => (
              <li key={index} className="companion-turn">
                {turn.learner_transcript ? (
                  <div className="bubble learner">
                    <span className="sr-only">You said: </span>{turn.learner_transcript}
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
                        Source:{" "}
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
                  <p className="small used-items">Nice! You used: {turn.used_items.map((used) => used.text).join(", ")}</p>
                ) : null}
                <div className="bubble companion">
                  <span lang={turn.language_code}>{turn.reply}</span>
                  {showSupport[index] ? <span className="support small" lang={turn.support_language_code}>{turn.reply_support}</span> : null}
                  <span className="row bubble-actions">
                    {turn.audio ? (
                      <button type="button" className="btn ghost small" onClick={() => playAudio(turn, playerRef.current)}>
                        Play again
                      </button>
                    ) : null}
                    <button type="button" className="btn ghost small"
                      aria-pressed={!!showSupport[index]}
                      onClick={() => setShowSupport((previous) => ({ ...previous, [index]: !previous[index] }))}>
                      Vietnamese
                    </button>
                  </span>
                </div>
                {turn.practice_suggestion && onPractice ? (
                  <div className="bubble suggestion" aria-label="Practice suggestion">
                    <span className="small" lang={turn.support_language_code}>{turn.practice_suggestion.reason}</span>
                    <button type="button" className="btn secondary small"
                      onClick={() => onPractice(turn.practice_suggestion!)}>
                      Open {TOOL_LABEL[turn.practice_suggestion.tool]}
                    </button>
                  </div>
                ) : null}
              </li>
            ))}
          </ol>

          {phase === "starting" ? <p role="status">Starting the conversation…</p> : null}
          {phase === "thinking" ? <p role="status">Listening and thinking…</p> : null}
          {error ? <p className="error" role="alert">{error}</p> : null}
        </div>

        {phase !== "ready" ? (
          <aside className="companion-stage" data-phase={phase} aria-label="Conversation controls">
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
              <section className="companion-hints" aria-label="Hints">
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
                    <span className="small muted">Now say it in your own words.</span></p>
                ) : null}
                {hintLevel < 4 ? (
                  <button type="button" className="btn secondary small" onClick={() => setHintLevel((level) => level + 1)}>
                    {hintLevel === 0 ? "Need a hint?" : "Another hint"}
                  </button>
                ) : null}
              </section>
            ) : null}

            <div className="row companion-controls">
              {phase === "idle" ? (
                <button type="button" className="btn primary" onClick={() => void startRecording()}>
                  Tap to speak
                </button>
              ) : null}
              {phase === "recording" ? (
                <button type="button" className="btn primary recording" onClick={() => void stopRecording()}>
                  Tap to send ({Math.ceil((MAX_UTTERANCE_MS - elapsedMs) / 1000)}s)
                </button>
              ) : null}
              {phase === "finished" && latest && latest.follow_ups.length > 0 ? (
                <FollowUpList items={latest.follow_ups} />
              ) : null}
              {phase === "finished" || phase === "failed" ? (
                <button type="button" className="btn primary" onClick={() => void begin()}>
                  Start a new conversation
                </button>
              ) : null}
              <button type="button" className="btn ghost" onClick={leave}>
                {embedded ? "End conversation" : "Leave"}
              </button>
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}
