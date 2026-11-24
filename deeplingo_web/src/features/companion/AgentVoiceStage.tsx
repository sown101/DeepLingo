import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import ChevronDown from "lucide-react/icons/chevron-down";
import Keyboard from "lucide-react/icons/keyboard";
import Mic from "lucide-react/icons/mic";
import MicOff from "lucide-react/icons/mic-off";
import PhoneOff from "lucide-react/icons/phone-off";
import Send from "lucide-react/icons/send";
import Sparkles from "lucide-react/icons/sparkles";
import { Mascot } from "../../design/Mascot";
import { T, useT } from "../../i18n/i18n";
import { MAX_TYPED_CHARS } from "./realtimeClient";
import type { CompanionRequest } from "./companionModels";
import type { MyWord } from "../words/wordsModels";
import { HelpRequestButtons } from "./AgentLiveParts";
import { useHelpTrayAnimation, useSmoothChatScroll } from "./useChatMotion";
import "./agent.css";

export type AgentVoicePhase = "idle" | "connecting" | "live" | "ended" | "failed";

/** A result that is known now (live voice) or once Tata has answered (the text channel). */
type Done = boolean | Promise<boolean>;

function whenDone(result: Done | undefined, then: () => void) {
  if (result === true) then();
  else if (result instanceof Promise) void result.then(ok => { if (ok) then(); });
}

/** The one Tata screen (PRD FR-3.2, 2026-11-24): the Agent page, Tata's panel and the video panel all show it.
 * The learner speaks or types, never both: the keyboard pauses the microphone and the microphone closes the keyboard.
 * When speaking is not possible (`voiceBlocked`), the microphone is disabled with its reason and the keyboard stays open. */
export function AgentVoiceStage({ phase, compact = false, paused, remaining, topic, status, words, wordsLoading, wordsFailed,
  permissions, actions, feedback, error, canStart, voiceBlocked, busy = false, helpLabel, onStart, onPause, onEnd, onRequest,
  onRetryWords, utterance, hintWord, helping, helpCard, choices, pronunciation, transcript, onType }: {
  phase: AgentVoicePhase; compact?: boolean; paused: boolean; remaining: number | null; topic?: string | null;
  /** Replaces the listening status, for example while Tata answers a typed turn. */
  status?: string | null;
  /** The saved words to show; null shows none (the narrow panels). */
  words: MyWord[] | null; wordsLoading: boolean; wordsFailed: boolean;
  permissions: ReactNode; actions?: ReactNode; feedback: ReactNode; error: string | null; canStart: boolean;
  /** Why the learner cannot speak now; null when the microphone can be used. */
  voiceBlocked: string | null;
  /** Tata is starting or answering: nothing can be sent yet. */
  busy?: boolean;
  helpLabel: string;
  utterance: string | null;
  hintWord: string | null; helping: boolean; helpCard?: ReactNode; choices?: ReactNode; pronunciation?: ReactNode;
  transcript?: ReactNode;
  /** Starts a conversation by speaking, or by typing (the microphone starts paused). */
  onStart: (typing: boolean) => void; onPause: () => void; onEnd: () => void; onRetryWords: () => void;
  /** A help button with the words typed so far; true when those words were sent with it. */
  onRequest: (request: CompanionRequest, words: string) => Done;
  /** PRD 8.3: send what the learner typed instead of saying it; false when it could not be sent. */
  onType: (text: string) => Done;
}) {
  const t = useT();
  const [toolsOpen, setToolsOpen] = useState(false);
  const feedRef = useRef<HTMLDivElement | null>(null);
  const trayRef = useRef<HTMLDivElement | null>(null);
  // Typing pauses the microphone; sending or tapping the microphone goes back to speaking.
  const [typing, setTyping] = useState(false);
  const [draft, setDraft] = useState("");
  const live = phase === "live";
  const connecting = phase === "connecting";
  const keyboard = typing || voiceBlocked !== null;
  function openKeyboard() {
    setTyping(true);
    if (!paused) onPause();
  }
  function backToVoice() {
    setTyping(false);
    if (paused) onPause();
  }
  function start(byTyping: boolean) {
    setTyping(byTyping);
    onStart(byTyping);
  }
  function sendTyped(event: FormEvent) {
    event.preventDefault();
    const text = draft;
    whenDone(onType(text), () => {
      setDraft(current => (current === text ? "" : current));
      if (voiceBlocked === null) backToVoice();
    });
  }
  function request(kind: CompanionRequest) {
    const text = draft;
    whenDone(onRequest(kind, text), () => setDraft(current => (current === text ? "" : current)));
  }
  useSmoothChatScroll(feedRef, live);
  useHelpTrayAnimation(trayRef, toolsOpen && live);
  useEffect(() => {
    const feed = feedRef.current;
    if (live && feed) feed.scrollTop = feed.scrollHeight;
  }, [live, utterance, helpCard, actions, choices, transcript]);
  const wordsBlock = words && !connecting && !error && phase !== "ended" ? <div className="agent-words">
    {wordsLoading ? <div className="agent-chips" aria-label={t("Loading words…")}><span className="dl-skel" /><span className="dl-skel" /><span className="dl-skel" /></div>
      : wordsFailed ? <div className="agent-words-failure"><span><T>Your words could not be loaded.</T></span><button className="dl-btn dl-btn--secondary dl-btn--sm" onClick={onRetryWords}><T>Retry</T></button></div>
      : words.length ? <div className="agent-chips">{words.map(word => <span key={word.conceptId} lang={word.languageCode}
        className={`dl-chip dl-chip--${live && helping && word.text === hintWord ? "hint" : live && word.rung >= 4 ? "independent" : live && word.rung === 3 ? "assisted" : "todo"}`}>{word.text}</span>)}</div>
      : !live ? <p className="agent-empty-words"><T>Your notebook has no saved words yet. You can still talk freely.</T></p> : null}
  </div> : null;
  const reason = voiceBlocked ? <p className="agent-voice-note" role="status">{voiceBlocked}</p> : null;
  const listening = !paused && !helping && voiceBlocked === null && !status;

  return <div className={`realtime-screen agent-voice${compact ? " agent-voice--compact" : ""}`} data-phase={phase}>
    {live ? <>
      <div className="agent-live-header">
        <div className="agent-live-who">
          <div className={`agent-live-avatar-wrap${listening ? " agent-live-avatar-wrap--active" : ""}`}>
            <Mascot state={busy ? "think" : voiceBlocked !== null ? "idle" : paused ? "sleepy" : helping ? "think" : "listen"} className="agent-live-avatar" />
          </div>
          <div className="agent-live-text">
            <div className="agent-status" aria-live="polite">
              <span>{status ?? (keyboard ? t("Type what you want to say") : paused ? t("Microphone paused") : helping ? t("Tata is giving a hint") : t("Listening to you"))}</span>
              {listening ? <span className="dl-wave" aria-hidden="true"><i /><i /><i /><i /></span> : null}
            </div>
            {topic ? <span className="agent-live-topic">{t("Topic: {topic}", { topic })}</span> : null}
          </div>
        </div>
        {remaining !== null ? <span className="agent-timer agent-timer--inline" aria-label={t("Time left")}>
          {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}
        </span> : null}
      </div>
      {wordsBlock}
      <div className="agent-chat-feed" ref={feedRef}>
        {transcript ?? (utterance ? <p className="agent-say" aria-live="polite">{utterance}</p> : null)}
        {pronunciation}
        {choices}
        {helpCard ? <div className="agent-live-help">{helpCard}</div> : null}
        {actions}
        {error ? <p className="error" role="alert">{t(error)}</p> : null}
      </div>
      <div className="agent-bottom-bar">
        {toolsOpen ? <div className="agent-live-tools--tray" ref={trayRef}>
          <HelpRequestButtons hintLabel={helpLabel} disabled={busy} onRequest={request} />
        </div> : null}
        {reason}
        {keyboard ? <form className="row companion-type agent-type" onSubmit={sendTyped}>
          {/* No lang: the learner may type in the learning language or in their own. */}
          <input type="text" value={draft} maxLength={MAX_TYPED_CHARS} autoFocus
            aria-label={t("Type what you want to say")} placeholder={t("Type what you want to say")}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && event.nativeEvent.isComposing) event.preventDefault(); }} />
          <button type="submit" aria-label={t("Send")} title={t("Send")}
            className="dl-btn dl-btn--primary companion-send-btn" disabled={!draft.trim() || busy}>
            <Send size={16} aria-hidden="true" />
          </button>
        </form> : null}
        <div className="agent-bottom-dock">
          <button
            type="button"
            aria-label={toolsOpen ? t("Hide help") : t("Help")}
            title={toolsOpen ? t("Hide help") : t("Help")}
            className="dl-btn dl-btn--secondary agent-tools-toggle"
            aria-expanded={toolsOpen}
            onClick={() => setToolsOpen(open => !open)}
          >
            {toolsOpen ? <ChevronDown size={18} aria-hidden="true" /> : <Sparkles size={18} aria-hidden="true" />}
          </button>
          {/* An input tool beside Help, not a session control: the session controls stay microphone and End. */}
          {voiceBlocked === null ? <button type="button" className="dl-btn dl-btn--secondary agent-tools-toggle agent-keyboard-btn"
            aria-label={t("Type instead")} title={t("Type instead")} aria-pressed={typing}
            onClick={typing ? backToVoice : openKeyboard}>
            <Keyboard size={18} aria-hidden="true" />
          </button> : null}
          <div className="agent-session-controls">
            {voiceBlocked !== null ? <button type="button" className="agent-mic" aria-label={t("Microphone unavailable")}
              aria-pressed={false} disabled>
              <MicOff size={24} aria-hidden="true" />
            </button> : <button type="button" className="agent-mic" aria-label={typing ? t("Speak instead") : paused ? t("Resume microphone") : t("Pause microphone")}
              aria-pressed={!paused} onClick={typing ? backToVoice : onPause}>
              {paused ? <MicOff size={24} aria-hidden="true" /> : <Mic size={24} aria-hidden="true" />}
            </button>}
            <button type="button" className="dl-icon-btn agent-end-btn" aria-label={t("End")} title={t("End")} disabled={busy} onClick={onEnd}>
              <PhoneOff size={18} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </> : <div className="agent-stage">
      {!error ? <Mascot state={phase === "ended" ? "happy" : "idle"} className={connecting ? "agent-stage-mascot session" : "agent-stage-mascot"} /> : null}
      {connecting ? <p className="agent-status" role="status"><T>Connecting to Tata…</T></p> : null}
      {error ? <section className="dl-card dl-state agent-stage-error" role="alert">
        <div className="dl-state__icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path fillRule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v7h-2zm0 9h2v2h-2z" /></svg></div>
        <h2 className="dl-state__title"><T>The conversation could not start</T></h2>
        <p className="dl-state__body">{t(error)}</p>
        {canStart ? <button type="button" className="dl-btn dl-btn--secondary" onClick={() => start(typing)}><T>Retry</T></button> : null}
      </section> : null}
      {wordsBlock}
      {actions}
      {feedback}
      {!connecting ? permissions : null}
      {!connecting && !error && canStart ? <div className="agent-start-row">
        <button type="button" className="dl-btn dl-btn--primary dl-btn--lg agent-start" disabled={voiceBlocked !== null}
          onClick={() => start(false)}>
          {phase === "idle" ? t("Start talking") : t("Start again")}
        </button>
        <button type="button" className="dl-btn dl-btn--secondary agent-tools-toggle agent-keyboard-btn"
          aria-label={t("Type instead")} title={t("Type instead")} onClick={() => start(true)}>
          <Keyboard size={18} aria-hidden="true" />
        </button>
      </div> : null}
      {!connecting && !error && canStart ? reason : null}
    </div>}
  </div>;
}
