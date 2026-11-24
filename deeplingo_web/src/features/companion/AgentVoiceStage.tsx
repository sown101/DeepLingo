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
import type { MyWord } from "../words/wordsModels";
import { useHelpTrayAnimation, useSmoothChatScroll } from "./useChatMotion";

export type AgentVoicePhase = "idle" | "connecting" | "live" | "ended" | "failed";

export function AgentVoiceStage({ phase, paused, remaining, words, wordsLoading, wordsFailed, compact = false,
  permissions, actions, feedback, error, canStart, helpLabel, onStart, onPause, onEnd, onHelp, onRetryWords,
  tools, utterance, hintWord, helping, helpCard, errorActions, choices, pronunciation, transcript, onType }: {
  phase: AgentVoicePhase; paused: boolean; remaining: number | null;
  words: MyWord[]; wordsLoading: boolean; wordsFailed: boolean; compact?: boolean;
  permissions: ReactNode; actions?: ReactNode; feedback: ReactNode; error: string | null; canStart: boolean;
  helpLabel: string; tools: ReactNode;
  utterance: string | null;
  hintWord: string | null; helping: boolean; helpCard?: ReactNode; choices?: ReactNode; pronunciation?: ReactNode;
  transcript?: ReactNode;
  errorActions?: ReactNode;
  onStart: () => void; onPause: () => void; onEnd: () => void; onHelp: () => void; onRetryWords: () => void;
  /** PRD 8.3: send what the learner typed instead of saying it; false when it could not be sent. */
  onType?: (text: string) => boolean;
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
  function openKeyboard() {
    setTyping(true);
    if (!paused) onPause();
  }
  function backToVoice() {
    setTyping(false);
    if (paused) onPause();
  }
  function sendTyped(event: FormEvent) {
    event.preventDefault();
    if (onType?.(draft)) {
      setDraft("");
      backToVoice();
    }
  }
  useSmoothChatScroll(feedRef, live);
  useHelpTrayAnimation(trayRef, toolsOpen && live);
  useEffect(() => {
    const feed = feedRef.current;
    if (live && feed) feed.scrollTop = feed.scrollHeight;
  }, [live, utterance, helpCard, actions, choices, transcript]);
  const wordsBlock = !compact && !connecting && !error && phase !== "ended" ? <div className="agent-words">
    {wordsLoading ? <div className="agent-chips" aria-label={t("Loading words…")}><span className="dl-skel" /><span className="dl-skel" /><span className="dl-skel" /></div>
      : wordsFailed ? <div className="agent-words-failure"><span><T>Your words could not be loaded.</T></span><button className="dl-btn dl-btn--secondary dl-btn--sm" onClick={onRetryWords}><T>Retry</T></button></div>
      : words.length ? <div className="agent-chips">{words.map(word => <span key={word.conceptId} lang={word.languageCode}
        className={`dl-chip dl-chip--${live && helping && word.text === hintWord ? "hint" : live && word.rung >= 4 ? "independent" : live && word.rung === 3 ? "assisted" : "todo"}`}>{word.text}</span>)}</div>
      : !live ? <p className="agent-empty-words"><T>Your notebook has no saved words yet. You can still talk freely.</T></p> : null}
  </div> : null;

  return <div className="realtime-screen agent-voice" data-phase={phase}>
    {live ? <>
      <div className="agent-live-header">
        <div className="agent-live-who">
          <div className={`agent-live-avatar-wrap${!paused ? " agent-live-avatar-wrap--active" : ""}`}>
            <Mascot state={paused ? "sleepy" : helping ? "think" : "listen"} className="agent-live-avatar" />
          </div>
          <div className="agent-status" aria-live="polite">
            <span>{typing ? t("Type what you want to say") : paused ? t("Microphone paused") : helping ? t("Tata is giving a hint") : t("Listening to you")}</span>
            {!paused && !helping ? <span className="dl-wave" aria-hidden="true"><i /><i /><i /><i /></span> : null}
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
      </div>
      <div className="agent-bottom-bar">
        {toolsOpen ? <div className="agent-live-tools agent-live-tools--tray" ref={trayRef}>
          <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" onClick={onHelp}>
            <Sparkles size={14} aria-hidden="true" /><span>{helpLabel}</span>
          </button>
          {tools}
        </div> : null}
        {typing ? <form className="row companion-type agent-type" onSubmit={sendTyped}>
          {/* No lang: the learner may type in the learning language or in their own. */}
          <input type="text" value={draft} maxLength={MAX_TYPED_CHARS} autoFocus
            aria-label={t("Type what you want to say")} placeholder={t("Type what you want to say")}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && event.nativeEvent.isComposing) event.preventDefault(); }} />
          <button type="submit" aria-label={t("Send")} title={t("Send")}
            className="dl-btn dl-btn--primary companion-send-btn" disabled={!draft.trim()}>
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
          {onType ? <button type="button" className="dl-btn dl-btn--secondary agent-tools-toggle agent-keyboard-btn"
            aria-label={t("Type instead")} title={t("Type instead")} aria-pressed={typing}
            onClick={typing ? backToVoice : openKeyboard}>
            <Keyboard size={18} aria-hidden="true" />
          </button> : null}
          <div className="agent-session-controls">
            <button type="button" className="agent-mic" aria-label={typing ? t("Speak instead") : paused ? t("Resume microphone") : t("Pause microphone")}
              aria-pressed={!paused} onClick={typing ? backToVoice : onPause}>
              {paused ? <MicOff size={24} aria-hidden="true" /> : <Mic size={24} aria-hidden="true" />}
            </button>
            <button type="button" className="dl-icon-btn agent-end-btn" aria-label={t("End")} title={t("End")} onClick={onEnd}>
              <PhoneOff size={18} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </> : <div className="agent-stage">
      {!compact && !error ? <Mascot state={phase === "ended" ? "happy" : "idle"} className={connecting ? "agent-stage-mascot session" : "agent-stage-mascot"} /> : null}
      {connecting ? <p className="agent-status" role="status"><T>Connecting to Tata…</T></p> : null}
      {error ? <section className="dl-card dl-state agent-stage-error" role="alert">
        <div className="dl-state__icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path fillRule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v7h-2zm0 9h2v2h-2z" /></svg></div>
        <h2 className="dl-state__title"><T>Voice could not start</T></h2>
        <p className="dl-state__body">{t(error)}</p>
        {canStart ? <button type="button" className="dl-btn dl-btn--secondary" onClick={onStart}><T>Retry</T></button> : null}
        {errorActions}
      </section> : null}
      {wordsBlock}
      {actions}
      {feedback}
      {!connecting ? permissions : null}
      {!connecting && !error && canStart ? <button type="button" className="dl-btn dl-btn--primary dl-btn--lg dl-btn--block agent-start" onClick={onStart}>
        {phase === "idle" ? t("Start talking") : t("Start again")}
      </button> : null}
    </div>}
  </div>;
}
