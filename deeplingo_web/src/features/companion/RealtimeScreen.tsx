import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Badge } from "@astryxdesign/core/Badge";
import { Card } from "@astryxdesign/core/Card";
import { ChatMessage, ChatMessageBubble } from "@astryxdesign/core/Chat";
import "@astryxdesign/core/astryx.css";
import { useContainer } from "../../app/container";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { createPcmPlayer, type PcmPlayer } from "../../lib/audio/pcmPlayer";
import { FollowUpList } from "../plan/FollowUpList";
import { SessionAnalysis } from "./SessionAnalysis";
import { RoleplaySetup } from "./RoleplaySetup";
import type { AnalysisReference } from "./sessionAnalysisModels";
import { localDay, type PlanItem } from "../plan/planModels";
import { OFFER_PATHS, type OfferKind,
  RealtimeSession,
  realtimeUrl,
  type RealtimeCorrection,
  type RealtimeEvent,
  type RealtimeHint,
  type GrammarExplanation,
  type RealtimeSuggestion,
  type SessionSummary,
  type RealtimeLookup,
  type SaveWordOffer,
  type StudyRequestNotice,
  type OpeningChoice,
  type TurnPronunciation,
  speechOnly,
} from "./realtimeClient";
import { ActionCard, GrammarCard, HintCard, OpeningChoices, OptionsCard, PronunciationNote } from "./AgentLiveParts";
import type { AgentAction, CompanionRequest, PracticeSuggestion } from "./companionModels";
import { T, useT, tr } from "../../i18n/i18n";
import { AgentVoiceStage, type AgentVoicePhase } from "./AgentVoiceStage";
import { entryFrom } from "./agentConversationParams";
import { StudyRequestCard } from "./StudyRequestCard";
import { TranscriptConsentPrompt } from "./TranscriptConsentPrompt";
import { TextHints, TextTurns, useTextChannel, type TextContext, type TextPhase } from "./textChannel";

interface Line {
  role: "learner" | "companion";
  text: string;
  /** PRD 8.3: typed instead of spoken; it is never scored. */
  typed?: boolean;
}

type Card =
  | { kind: "suggestions"; items: RealtimeSuggestion[] }
  | { kind: "natural"; items: RealtimeSuggestion[] }
  | { kind: "grammar"; grammar: GrammarExplanation }
  | { kind: "correction"; correction: RealtimeCorrection }
  | { kind: "lookup"; lookup: RealtimeLookup }
  | { kind: "study_request"; request: StudyRequestNotice }
  | { kind: "save_word"; offer: SaveWordOffer }
  | { kind: "action"; card: AgentAction };

/** What Tata is doing, for the panel header and the video page. */
export type CompanionPhase = "ready" | "starting" | "idle" | "recording" | "thinking" | "finished" | "failed";

const TEXT_PHASE: Record<TextPhase, CompanionPhase> = {
  off: "ready", starting: "starting", idle: "idle", thinking: "thinking", finished: "finished", failed: "failed",
};

const OFFER_LABEL: Record<OfferKind, string> = { review: "Review", grammar: "Grammar", notebook: "Notebook" };

const SEND_INTERVAL_MS = 100;

// Refusals that stop the conversation itself; any other refusal or failure only stops speaking, and typing goes on.
const CONVERSATION_ERRORS = new Set(["authentication_required", "companion_no_items", "companion_topic_not_found",
  "companion_video_not_found", "companion_video_not_ready", "language_profile_required"]);

export function realtimeErrorMessage(code: string): string {
  switch (code) {
    case "authentication_required":
      return tr("Sign in again to start.");
    case "companion_no_items":
      return tr("Watch and prepare a video first, then come back to practise.");
    case "companion_topic_not_found":
      return tr("That topic is no longer in your notebooks. Choose another.");
    case "companion_video_not_found":
      return tr("This video is no longer in your Library.");
    case "companion_video_not_ready":
      return tr("This video is not ready for conversation yet.");
    case "language_profile_required":
      return tr("Choose your learning language first.");
    default:
      return tr("The conversation could not start. Please try again.");
  }
}

/** The one line shown beside the disabled microphone: why speaking is not possible now. */
export function voiceUnavailableReason(code: string): string {
  switch (code) {
    case "realtime_not_available":
      return tr("Speaking is not open for this account yet. You can still type.");
    case "realtime_limit":
      return tr("You have used today's speaking time. You can still type.");
    case "voice_consent_required":
      return tr("Allow voice processing to speak. You can still type.");
    case "microphone_denied":
      return tr("Allow microphone access to speak. You can still type.");
    case "microphone_unavailable":
      return tr("No microphone is available. You can still type.");
    default:
      return tr("Speaking is not available right now. You can still type.");
  }
}

const END_REASON: Record<string, string> = {
  learner_ended: "You ended the conversation.",
  time_limit: "Time is up for this conversation.",
  consent_revoked: "The conversation ended because voice processing was turned off.",
  policy: "The conversation was stopped because a reply broke the practice rules.",
  provider_closed: "The connection to the companion closed.",
  internal_error: "The conversation stopped unexpectedly. Please try again.",
  invalid_audio: "The microphone sent audio we could not use.",
};


// Transcription arrives in pieces; consecutive pieces from the same speaker form one line. A typed line is whole.
function appendLine(lines: Line[], role: Line["role"], text: string, typed = false): Line[] {
  const last = lines[lines.length - 1];
  if (typed) {
    const closed = last && !last.text.endsWith("\n") ? [...lines.slice(0, -1), { ...last, text: `${last.text}\n` }] : lines;
    return [...closed, { role, text: `${text.trim()}\n`, typed: true }];
  }
  if (last && last.role === role && !last.text.endsWith("\n")) {
    return [...lines.slice(0, -1), { role, text: last.text + text }];
  }
  return [...lines, { role, text: text.trimStart() }];
}

/** The server's number of the spoken learner turn on this line (typed lines are not counted); 0 when not one. */
function spokenTurn(lines: Line[], index: number): number {
  const line = lines[index];
  return line.role === "learner" && !line.typed
    ? lines.slice(0, index + 1).filter(item => item.role === "learner" && !item.typed).length : 0;
}

/** The lines a learner may read: speech only, so a marker or a silence never shows as a line. */
function visibleLines(lines: Line[]): Line[] {
  return lines.flatMap(line => {
    const text = speechOnly(line.text);
    return text.trim() ? [{ ...line, text }] : [];
  });
}

/** The agent on the watch screen: it talks about the part being watched, and the video waits for the learner. */
export interface WatchingVideo {
  item: string;
  /** The transcript part playing when the learner presses talk. */
  segmentId: () => string | null;
  /** Pressing talk pauses the video; it is not resumed until the learner says so. */
  onTalk: () => void;
}

/** The one Tata screen (PRD FR-3.2, 2026-11-24). Live voice when it can start; otherwise, or when it stops, the same
 * screen goes on with typed turns through the text channel, chosen here and never by the learner. */
export function RealtimeScreen({ watching, fullPage = false, topicPicker = false, compact = false, onPhaseChange, onMicError, context, onTopicChange, onPractice }: {
  watching?: WatchingVideo; fullPage?: boolean; topicPicker?: boolean; compact?: boolean;
  onPhaseChange?: (phase: CompanionPhase) => void; onMicError?: (blocked: boolean) => void;
  context?: { entry: "video" | "home" | "review"; item: string | null; topicId?: string };
  onTopicChange?: (topicId: string) => void;
  /** Inside the video workspace: a practice suggestion opens that tool instead of leaving the page. */
  onPractice?: (suggestion: PracticeSuggestion) => void;
}) {
  const t = useT();
  const [params] = useSearchParams();
  const selected = watching ? { entry: "video" as const, item: watching.item } : context ?? entryFrom(params);
  const { config, gateway, companion, lists, words, onboarding } = useContainer();
  const queryClient = useQueryClient();
  // Subscribed, so the saved words follow the profile once it has loaded.
  const profileQuery = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile(), retry: false });
  const language = profileQuery.data?.learning_language ?? undefined;
  const previewWords = useQuery({ queryKey: ["agent", "saved-words", language, selected?.item],
    queryFn: () => words.list(language, selected?.item ?? undefined), enabled: fullPage, retry: false });
  // The learner's one voice consent is read before any conversation; the server enforces it as well.
  const consentQuery = useQuery({ queryKey: ["agent-consent"], queryFn: () => companion.getAgentConsent(), retry: false });
  const allow = useMutation({
    mutationFn: () => companion.setAgentConsent(true),
    onSuccess: (consent) => queryClient.setQueryData(["agent-consent"], consent),
  });
  const granted = consentQuery.data?.status === "granted";
  // Free conversation only: the agent picks the words, the learner may change the topic.
  const [topicId, setTopicId] = useState(context?.topicId ?? params.get("topic") ?? "");
  const [scenarioId, setScenarioId] = useState(params.get("scenario") ?? "hotel");
  const [swapRoles, setSwapRoles] = useState(params.get("swap") === "1");
  const scenarios = useQuery({ queryKey: ["agent-scenarios"], queryFn: () => companion.scenarios(), enabled: topicPicker, retry: false });
  const scenarioReady = !topicPicker || scenarios.data?.some(item => item.id === scenarioId) === true;
  const wantsTopic = !watching && selected?.entry === "home";
  const notebooks = useQuery({ queryKey: ["agent-topics"], queryFn: () => lists.list(), retry: false, enabled: wantsTopic });
  const [phase, setPhase] = useState<AgentVoicePhase>("idle");
  // "text": this conversation goes on through the text channel; `voiceBlocked` says why speaking stopped.
  const [channel, setChannel] = useState<"live" | "text">("live");
  const [voiceBlocked, setVoiceBlocked] = useState<string | null>(null);
  const text = useTextChannel(selected?.entry ?? "home", selected?.item ?? null);
  const [paused, setPaused] = useState(false);
  const muted = useRef(false);
  const serverEnded = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [topic, setTopic] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [cards, setCards] = useState<Card[]>([]);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [ended, setEnded] = useState<{ reason: string; followUps: PlanItem[]; analysis?: AnalysisReference; summary?: SessionSummary } | null>(null);
  const [helpStep, setHelpStep] = useState(0);
  const [hint, setHint] = useState<RealtimeHint | null>(null);
  const [choices, setChoices] = useState<OpeningChoice[]>([]);
  const [pronunciation, setPronunciation] = useState<TurnPronunciation[]>([]);
  const [tasks, setTasks] = useState<PlanItem[]>([]);
  const [offer, setOffer] = useState<OfferKind | null>(null);
  const session = useRef<RealtimeSession | null>(null);
  const recorder = useRef<PcmRecorder | null>(null);
  const player = useRef<PcmPlayer | null>(null);
  const sampleRate = useRef(24_000);
  const timers = useRef<number[]>([]);
  const deadline = useRef(0);
  const attempt = useRef(0);
  // Read when the socket closes, to tell a dropped conversation from one that already ended or failed.
  const phaseRef = useRef(phase);
  useEffect(() => { phaseRef.current = phase; }, [phase]);

  const reported: CompanionPhase = channel === "text" ? TEXT_PHASE[text.phase]
    : phase === "idle" ? "ready" : phase === "connecting" ? "starting" : phase === "live" ? (paused ? "idle" : "recording")
    : phase === "ended" ? "finished" : "failed";
  useEffect(() => { onPhaseChange?.(reported); }, [reported, onPhaseChange]);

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

  /** The selectors the server checks, the same for both channels. */
  function selectors(): TextContext {
    const segmentId = watching?.segmentId() ?? (selected?.entry === "video" ? params.get("segment") : null);
    return { ...(topicId && wantsTopic ? { topic_id: topicId } : {}), ...(segmentId ? { segment_id: segmentId } : {}),
      ...(topicPicker ? { scenario_id: scenarioId, swap_roles: swapRoles } : {}) };
  }

  /** Live voice is unavailable or stopped: the same screen goes on typed, through the text channel. */
  function continueTyped(code: string, consented: boolean) {
    attempt.current += 1; // late events of the live attempt are ignored
    session.current?.close();
    session.current = null;
    stopMedia();
    setHint(null);
    setChoices([]);
    setHelpStep(0);
    muted.current = false;
    setPaused(false);
    setError(null);
    setVoiceBlocked(voiceUnavailableReason(code));
    setChannel("text");
    if (code === "voice_consent_required") void queryClient.invalidateQueries({ queryKey: ["agent-consent"] });
    // A consented session reads replies aloud and keeps notes; without the consent it is text only.
    void text.start(selectors(), !consented || code === "voice_consent_required");
  }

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
          if (!muted.current && chunk && chunk.length > 0) session.current?.sendAudio(chunk);
        }, SEND_INTERVAL_MS));
        break;
      case "audio_format":
        sampleRate.current = event.sample_rate;
        break;
      case "transcript":
        if (event.role === "learner") {
          setHelpStep(0); // a new question starts the ladder again
          setHint(null);
          setChoices([]);
          watching?.onTalk(); // the video waits while the learner speaks, even if it was started again
        }
        setLines((current) => appendLine(current, event.role, event.text, event.typed === true));
        break;
      case "turn_complete":
        setLines((current) => current.map((line, index) =>
          index === current.length - 1 && !line.text.endsWith("\n") ? { ...line, text: `${line.text}\n` } : line));
        break;
      case "interrupted":
        player.current?.flush();
        break;
      case "tasks":
        setTasks(event.items);
        break;
      case "offer":
        setOffer(event.kind);
        break;
      case "roleplay":
        setTopic(event.title);
        break;
      case "hint":
        setHint(event.hint); // one card that grows: each step replaces the one before
        setHelpStep(event.hint.level);
        break;
      case "choices":
        setChoices(event.items);
        break;
      case "pronunciation":
        setPronunciation((current) => [...current.filter(item => item.turn !== event.score.turn), event.score]);
        break;
      case "suggestions":
        setCards((current) => [...current, { kind: "suggestions", items: event.items }]);
        break;
      case "natural":
        setCards((current) => [...current, { kind: "natural", items: event.items }]);
        break;
      case "grammar":
        setCards((current) => [...current, { kind: "grammar", grammar: event.grammar }]);
        break;
      case "correction":
        setCards((current) => [...current, { kind: "correction", correction: event.correction }]);
        break;
      case "looked_up":
        setCards((current) => [...current, { kind: "lookup", lookup: event.lookup }]);
        break;
      case "study_request":
        setCards((current) => [...current, { kind: "study_request", request: event.request }]);
        break;
      case "save_word":
        setCards((current) => [...current, { kind: "save_word", offer: event.offer }]);
        break;
      case "action":
        setCards((current) => [...current, { kind: "action", card: event.card }]);
        break;
      case "ended":
        serverEnded.current = true;
        setEnded({ reason: event.reason, followUps: event.follow_ups, analysis: event.analysis,
          summary: event.summary });
        setPhase("ended");
        setHint(null);
        setChoices([]);
        stopMedia();
        break;
      case "error":
        if (CONVERSATION_ERRORS.has(event.code)) {
          attempt.current += 1;
          session.current?.close();
          session.current = null;
          setError(realtimeErrorMessage(event.code));
          setPhase("failed");
          stopMedia();
        } else continueTyped(event.code, granted);
        break;
    }
  }

  /** Starts a conversation by speaking or by typing; typing starts live voice with the microphone paused. */
  async function start(typing = false) {
    if (!selected || !scenarioReady) return;
    const currentAttempt = ++attempt.current;
    const isCurrent = () => attempt.current === currentAttempt;
    watching?.onTalk();
    session.current?.close();
    session.current = null;
    stopMedia();
    text.reset();
    setChannel("live");
    setVoiceBlocked(null);
    setError(null);
    onMicError?.(false);
    setLines([]);
    setCards([]);
    setHint(null);
    setChoices([]);
    setPronunciation([]);
    setHelpStep(0);
    setTasks([]);
    setOffer(null);
    setEnded(null);
    setTopic(null);
    setRemaining(null);
    serverEnded.current = false;
    muted.current = typing;
    setPaused(typing);
    // Without the voice consent nothing is sent to a voice service: the conversation is typed, text only.
    if (!granted) {
      setPhase("idle");
      continueTyped("voice_consent_required", false);
      return;
    }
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
      const capture = await startPcmRecorder(undefined, { streaming: true });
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
          if (serverEnded.current) {
            setPhase("ended");
            return;
          }
          if (phaseRef.current === "connecting" || phaseRef.current === "live") continueTyped("realtime_unavailable", true);
        },
      });
      session.current = live;
      live.open(auth.accessToken, { entry: selected.entry, library_item_id: selected.item, day: localDay(), ...selectors() });
    } catch (cause) {
      if (!isCurrent()) return;
      if (cause instanceof MicrophoneError) onMicError?.(true);
      continueTyped(cause instanceof MicrophoneError
        ? cause.kind === "denied" ? "microphone_denied" : "microphone_unavailable"
        : "realtime_unavailable", true);
    }
  }

  // Opening the agent starts the conversation; the first time, the consent above comes first.
  const autoStarted = useRef(false);
  useEffect(() => {
    if (!fullPage || topicPicker || autoStarted.current || !granted || phase !== "idle" || !scenarioReady) return;
    autoStarted.current = true;
    void start();
    // start only reads state that is settled when this runs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fullPage, topicPicker, granted, phase, scenarioReady]);

  if (!selected) {
    return (
      <div className="stack">
        <p className="error" role="alert"><T>This conversation link is not valid.</T></p>
        <Link to="/home" className="dl-btn dl-btn--secondary"><T>Back home</T></Link>
      </div>
    );
  }

  const typed = channel === "text";
  const stagePhase: AgentVoicePhase = typed
    ? text.phase === "finished" ? "ended" : text.phase === "failed" ? "failed" : text.phase === "off" ? "connecting" : "live"
    : phase;
  const live = stagePhase === "live";
  const conversationOver = stagePhase === "idle" || stagePhase === "ended" || stagePhase === "failed";
  const noConsent = consentQuery.isSuccess && !granted;
  const shownLines = visibleLines(lines);
  const permissions = <>
      {topicPicker && !live ? <>
        {scenarios.isPending ? <p role="status"><T>Loading situations…</T></p> : null}
        {scenarios.isError ? <div role="alert"><T>Situations could not be loaded.</T><button className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => void scenarios.refetch()}><T>Retry</T></button></div> : null}
        {scenarios.data ? <RoleplaySetup scenarios={scenarios.data} value={scenarioId} swapped={swapRoles} onScenario={setScenarioId} onSwap={setSwapRoles} /> : null}
      </> : null}
      {consentQuery.isError ? (
        <div role="alert">
          <p><T>Your voice settings could not be loaded.</T></p>
          <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={() => void consentQuery.refetch()}><T>Retry voice settings</T></button>
        </div>
      ) : null}
      {!live && noConsent ? (
        <div className="card stack">
          <p>
            <T>Voice conversations need your permission once. The agent processes your speech briefly, including sending audio to a speech service to score pronunciation, and does not store audio. You can switch this off any time in Profile.</T>
          </p>
          <button type="button" className="dl-btn dl-btn--primary" disabled={allow.isPending} onClick={() => allow.mutate()}><T>Allow voice processing</T></button>
          {allow.isError ? <p className="error small" role="alert"><T>That could not be saved. Please try again.</T></p> : null}
          {/* PRD FR-3.2 (2026-11-23): a text-only conversation says what happens to what is typed before it starts. */}
          <p className="muted small"><T>The AI processes what you type to respond. DeepLingo keeps the messages temporarily for this conversation.</T></p>
        </div>
      ) : null}
      {stagePhase === "idle" && granted ? <TranscriptConsentPrompt /> : null}
      {wantsTopic && (!fullPage || topicPicker) && conversationOver && notebooks.data && notebooks.data.length > 0 ? (
        <label className="stack tight"><T>Topic</T>
          <select value={topicId} onChange={(event) => { setTopicId(event.target.value); onTopicChange?.(event.target.value); }}>
            <option value="">{t("Chosen for you")}</option>
            {notebooks.data.map((book) => <option key={book.id} value={book.id}>{book.name}</option>)}
          </select>
        </label>
      ) : null}

  </>;
  // The finished conversation: why it ended, the summary and next steps; the details list keeps the transcript.
  const textEnded = typed && text.phase === "finished";
  const endedView = textEnded ? { reason: "", followUps: text.latest?.follow_ups ?? [], analysis: text.feedback?.analysis,
    summary: undefined } : ended;
  const feedback = () => {
    const historyBlock = <>
      {cards.length > 0 ? (
        <section className="stack" aria-label={t("Help from the companion")}>
          {cards.map((card, index) => <HelpCard key={index} card={card} />)}
        </section>
      ) : null}

      {shownLines.length > 0 ? (
        <section className="stack agent-transcript" aria-label={t("Transcript")} aria-live="polite">
          {shownLines.map((line, index) => {
            const turn = spokenTurn(shownLines, index);
            const score = pronunciation.find(item => item.turn === turn);
            return <div key={index} className={`agent-line agent-line--${line.role === "learner" ? "me" : "tata"}`}>
              <span className="agent-line__who">{line.role === "learner" ? <T>You</T> : "Tata"}</span>
              <p className="agent-bubble">{line.text.trim()}</p>
              {score ? <PronunciationNote score={score} /> : null}
            </div>;
          })}
        </section>
      ) : null}
      {typed ? <TextTurns channel={text} onPractice={onPractice} /> : null}
    </>;
    if (!endedView) return null;
    const displaySummary: SessionSummary = endedView.summary ?? {
      spoken_turns: typed
        ? text.turns.filter((turn) => Boolean(turn.learner_transcript)).length
        : shownLines.filter((line) => line.role === "learner" && !line.typed).length,
      corrections: cards.filter((card) => card.kind === "correction").length,
      hints: cards.filter((card) => card.kind === "grammar" || card.kind === "lookup").length + (helpStep > 0 ? 1 : 0),
      suggestions: cards.filter((card) => card.kind === "suggestions" || card.kind === "natural").length,
      words_to_reuse: [],
    };
    return <section className="stack agent-ended-summary">
      <div className="card stack">
        <p className="agent-status">{END_REASON[endedView.reason] ? t(END_REASON[endedView.reason]) : <T>The conversation has ended.</T>}</p>
        <SummaryCard summary={displaySummary} />
        <FollowUpList items={endedView.followUps} />
        {endedView.analysis ? <SessionAnalysis analysis={endedView.analysis} /> : null}
        {selected.entry === "video" && params.get("scope") === "video" ?
          <Link className="dl-btn dl-btn--secondary" to={`/library/videos/${selected.item}/watch`}
                ><T>Watch this video</T></Link> : null}
      </div>
      {cards.length > 0 || shownLines.length > 0 || (typed && text.turns.length > 0) ? (
        <details className="card agent-ended-transcript">
          <summary><T>Conversation details</T></summary>
          <div className="stack">{historyBlock}</div>
        </details>
      ) : null}
    </section>;
  };
  const saved = previewWords.data?.words.filter(word => word.saved && word.status === "active").slice(0, 5) ?? [];
  const hasLearnerTurn = shownLines.some(line => line.role === "learner");
  // The latest help card; a notebook notice keeps the correction it came from in view.
  const [previousCard, latestCard] = [cards.at(-2), cards.at(-1)];
  const activeHint = !typed && helpStep > 0 ? hint : null;
  const hintWord = activeHint?.items[0]?.text ?? null;
  const latestScore = pronunciation.at(-1);
  const liveTranscript = shownLines.length > 0 ? (
    <section className="stack agent-transcript" aria-label={t("Transcript")} aria-live="polite">
      {shownLines.map((line, index) => {
        const turn = spokenTurn(shownLines, index);
        const score = pronunciation.find(item => item.turn === turn);
        const isLearner = line.role === "learner";
        return (
          <ChatMessage
            key={index}
            sender={isLearner ? "user" : "assistant"}
            className={`agent-line agent-line--${isLearner ? "me" : "tata"}`}
          >
            <ChatMessageBubble
              className="agent-bubble"
              name={<span className="agent-line__who">{isLearner ? <T>You</T> : "Tata"}</span>}
              metadata={score ? <PronunciationNote score={score} /> : undefined}
            >
              {line.text.trim()}
            </ChatMessageBubble>
          </ChatMessage>
        );
      })}
    </section>
  ) : null;
  const liveCards = !typed && (activeHint || latestCard) ? <>
    {activeHint ? <HintCard hint={activeHint} /> : null}
    {latestCard?.kind === "study_request" && previousCard ? <HelpCard card={previousCard} /> : null}
    {latestCard ? <HelpCard card={latestCard} /> : null}
  </> : null;
  const textHints = typed && text.latest ? <TextHints channel={text} /> : null;
  function request(kind: CompanionRequest, words: string): boolean | Promise<boolean> {
    if (typed) return text.request(kind, words);
    const current = session.current;
    if (kind === "hint") current?.help();
    else if (kind === "suggest") current?.suggest();
    else if (kind === "explain") current?.explain();
    else current?.natural();
    return false; // live help does not take the typed words
  }
  return <AgentVoiceStage phase={stagePhase} compact={compact} paused={paused} remaining={typed ? null : remaining}
    topic={typed ? text.latest?.topic ?? topic : topic}
    status={typed ? text.phase === "thinking" ? t("Tata is thinking…") : text.phase === "starting" || text.phase === "off"
      ? t("Starting the conversation…") : null : null}
    busy={typed && text.phase !== "idle"}
    words={fullPage ? saved : null} wordsLoading={previewWords.isPending} wordsFailed={previewWords.isError}
    permissions={permissions} actions={!endedView && (tasks.length || offer) ? <div className="agent-actions">
      <FollowUpList items={tasks} />
      {offer ? <Link className="dl-btn dl-btn--primary" to={OFFER_PATHS[offer]}><T>{OFFER_LABEL[offer]}</T></Link> : null}
    </div> : null} error={typed ? text.error : error} canStart={consentQuery.isSuccess && scenarioReady}
    voiceBlocked={typed && !conversationOver ? voiceBlocked ?? voiceUnavailableReason("realtime_unavailable")
      : noConsent ? voiceUnavailableReason("voice_consent_required") : null}
    utterance={shownLines.at(-1)?.text.trim() ?? null}
    transcript={liveTranscript || (typed && text.turns.length > 0) ? <>
      {liveTranscript}
      {typed ? <TextTurns channel={text} onPractice={onPractice} /> : null}
    </> : null}
    choices={!typed && choices.length > 0 && !hasLearnerTurn ? <OpeningChoices choices={choices} onChoose={choice => { setChoices([]); session.current?.choose(choice.id); }} /> : null}
    pronunciation={!typed && latestScore && !hasLearnerTurn ? <PronunciationNote score={latestScore} /> : null}
    hintWord={hintWord} helping={activeHint !== null}
    helpCard={liveCards ?? textHints}
    feedback={endedView ? <div className="agent-feedback">{feedback()}</div> : null}
    helpLabel={t(typed || helpStep === 0 ? "Hint" : helpStep === 1 ? "More help" : "Show a full example")}
    onStart={(typing) => void start(typing)} onPause={() => { muted.current = !muted.current; setPaused(muted.current); }}
    onEnd={() => { if (typed) void text.finish(); else { stopMedia(); session.current?.end(); } }}
    onRequest={request}
    onRetryWords={() => void previewWords.refetch()}
    onType={(said) => (typed ? text.send(said) : session.current?.type(said) ?? false)} />;
}

function SummaryCard({ summary }: { summary: SessionSummary }) {
  const t = useT();
  return (
    <section aria-label={t("Session summary")}>
      <Card variant="muted" className="stack agent-summary-card">
        <div className="agent-results-head">
          <h2><T>Session results</T></h2>
          <Badge variant="neutral" label={summary.spoken_turns === 1 ? <T n={1}>{"You spoke {n} time."}</T> : <T n={summary.spoken_turns}>{"You spoke {n} times."}</T>} />
        </div>
        <div className="agent-summary-stats">
          <div className="agent-summary-stat">
            <strong>{summary.spoken_turns}</strong>
            <span><T>Spoken turns</T></span>
          </div>
          <div className="agent-summary-stat">
            <strong>{summary.corrections}</strong>
            <span><T>Corrections</T></span>
          </div>
          <div className="agent-summary-stat">
            <strong>{summary.hints + summary.suggestions}</strong>
            <span><T>Hints & ideas</T></span>
          </div>
        </div>
        <div className="row wrap">
          <Badge variant="info" label={summary.corrections === 1 ? <T n={1}>{"{n} correction"}</T> : <T n={summary.corrections}>{"{n} corrections"}</T>} />
          <Badge variant="neutral" label={summary.hints === 1 ? <T n={1}>{"{n} hint"}</T> : <T n={summary.hints}>{"{n} hints"}</T>} />
          <Badge variant="teal" label={summary.suggestions === 1 ? <T n={1}>{"{n} idea request"}</T> : <T n={summary.suggestions}>{"{n} idea requests"}</T>} />
        </div>
        {summary.words_to_reuse.length > 0 ? <p><T v1={summary.words_to_reuse.join(", ")}>{"Words to try again: {v1}"}</T></p> : null}
        {summary.weak_words ? <p><T v1={summary.weak_words.join(", ")}>{"Words to practise saying: {v1}"}</T></p> : null}
        {summary.error_types ? <p><T v1={summary.error_types.map((kind) => kind.replace(/_/g, " ")).join(", ")}>{"Grammar to review: {v1}"}</T></p> : null}
        {summary.grammar_notes ? (
          <>
            <ul className="stack tight">
              {summary.grammar_notes.map((entry) => (
                <li key={entry.code}>{entry.note}{entry.example ? <><br /><span className="muted">{entry.example}</span></> : null}</li>
              ))}
            </ul>
            <p className="muted small"><T>Short notes, not yet reviewed by an editor.</T></p>
          </>
        ) : null}
      </Card>
    </section>
  );
}

function SaveWordCard({ offer }: { offer: SaveWordOffer }) {
  const { words } = useContainer();
  const save = useMutation({ mutationFn: () => words.save({ source: "dictionary", language_code: offer.language_code,
    entry_id: offer.entry_id, sense_id: offer.sense_id }) });
  return (
    <div className="card stack">
      <strong>{offer.headword}</strong>
      {offer.meaning ? <p className="small">{offer.meaning}</p> : null}
      {save.isSuccess ? <p className="small" role="status"><T>Saved to your notebook.</T></p>
        : <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" disabled={save.isPending} onClick={() => save.mutate()}><T>Save to notebook</T></button>}
      {save.isError ? <p className="error small" role="alert"><T>That could not be saved. Please try again.</T></p> : null}
    </div>
  );
}

function HelpCard({ card }: { card: Card }) {
  if (card.kind === "study_request") return <StudyRequestCard request={card.request} />;
  if (card.kind === "save_word") return <SaveWordCard offer={card.offer} />;
  if (card.kind === "action") return <ActionCard card={card.card} />;
  if (card.kind === "grammar") return <GrammarCard grammar={card.grammar} />;
  if (card.kind === "suggestions" || card.kind === "natural") return <OptionsCard kind={card.kind} items={card.items} />;
  if (card.kind === "correction") {
    const { quote, suggestion, note } = card.correction;
    return (
      <div className="card stack">
        <strong><T>Try saying it this way</T></strong>
        <p><s>{quote}</s> → {suggestion}</p>
        <p className="muted small">{note}</p>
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
              <T>Source:</T> {entry.source_url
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
